#!/usr/bin/env python3

# Initial code from the example at
# https://shkspr.mobi/blog/2022/11/getting-started-with-mastodons-conversations-api/
# https://codeberg.org/edent/Mastodon_Tools

from mastodon import Mastodon
import sys, os

import tkinter as tk
# PhotoImage only supports an incredibly limited set of formats
from PIL import Image, ImageTk

import json
from treelib import Tree
import queue
from bs4 import BeautifulSoup
import re

# For downloading images:
import requests
from concurrent.futures import ThreadPoolExecutor
import hashlib

# import functools

from datetime import datetime
import dateutil.parser
import time


server_url = None
access_token = None

WIN_WIDTH = 800
WIN_HEIGHT = 800
POST_WIDTH = WIN_WIDTH - 20
LABEL_WIDTH = POST_WIDTH - 50

SFBACKGROUND = "white"
POSTBACKGROUND = "white"
AUTHORBACKGROUND = "#eeffff"
ROOTBACKGROUND = "lightblue"    # not normally visible
CANVASBACKGROUND = "#eeffee"    # not normally visible
CONTAINERBACKGROUND = 'yellow'  # not normally visible
TWEENPOSTSBACKGROUND = '#f3f3f3'
HIGHLIGHT_FG = 'white'
HIGHLIGHT_BG = 'purple'
DEFAULT_FG = 'white'
DEFAULT_BG = 'gray'

SIMPLETIMEFMT = '%H:%M  %b %d'

DAYS_IN_CACHE = 13

CHANGE_CHECK_INTERVAL = 180000      # milliseconds


def init_mastodon():
    """Read server and access token from ~/.config/mastothread.
       Return server_url and access_token.
    """
    try:
        configfile = os.path.expanduser('~/.config/mastothread')
        with open(configfile) as fp:
            for line in fp:
                name, val = [ s.strip() for s in line.split('=') ]
                # print("name", name, "val", val)
                if name == 'ACCESS_TOKEN':
                    access_token = val
                elif name == "SERVER":
                    server_url = val
    except Exception as e:
        print("Couldn't get Mastodon access token and server:", e)
        Usage(1)

    if not server_url:
        print("No Mastodon server specified")
        Usage(1)

    if not access_token:
        print("No Mastodon access token")
        Usage(1)

    return server_url, access_token


server_url, access_token = init_mastodon()
mastodon = Mastodon(api_base_url=server_url, access_token=access_token)


CACHEDIR = os.path.expanduser("~/.cache/mastothread")

# For mapping URLs to filenames: these are chars not allowed in cache filenames
BADCHARS = re.compile(r'''['\"\(\)&!:\/ ]''')


class MastoThreadWin:
    def __init__(self, statusid):
        self.root_status_id = statusid
        self.root_status = None

        # TkFrames for each post on display, indexed by the status id
        self.postframes = {}
        self.postlabels = {}
        self.indents = {}

        # Images in Tk labels are garbage collected and not saved,
        # so they need to be saved somewhere else.
        self.images = []

        self.last_updated = None
        self.posts_seen = []
        self.has_changed = True

        if not os.path.exists(CACHEDIR):
            os.mkdir(CACHEDIR)

        # Make the UI
        self.root = tk.Tk()
        self.root.title("Mastothread")
        self.root.geometry(f'{WIN_WIDTH}x{WIN_HEIGHT}')
        self.root.config(bg=ROOTBACKGROUND)
        self.root.bind('<Control-Key-q>', self.quit)

        # Make a bar across the top
        topbar = tk.Frame(self.root)
        tk.Label(topbar, text='Last refreshed:').pack(side=tk.LEFT, padx=5)
        self.last_refreshed_label = tk.Label(topbar)
        self.last_refreshed_label.pack(side=tk.LEFT, padx=5)
        self.refresh_button = tk.Button(topbar, text="Refresh",
                                        command=self.refresh)
        self.refresh_button.pack(side=tk.RIGHT, padx=5)
        topbar.pack(fill=tk.X, expand=False)

        # Thanks to https://blog.teclado.com/tkinter-scrollable-frames/
        container = tk.Frame(self.root, bg=CONTAINERBACKGROUND)
        self.canvas = tk.Canvas(container, bg=CANVASBACKGROUND)
        scrollbar = tk.Scrollbar(container, orient="vertical",
                                 command=self.canvas.yview)
        self.scrollable_frame = tk.Frame(self.canvas, bg=TWEENPOSTSBACKGROUND)
        self.scrollable_frame.bind("<Configure>", self.configure_scrollable)
        self.canvas_window = self.canvas.create_window(
            (0, 0), window=self.scrollable_frame, anchor="nw")
        self.scrollable_frame.columnconfigure(0, weight=1)
        self.canvas.bind("<Configure>", self.canvas_configure)

        self.canvas.configure(yscrollcommand=scrollbar.set)
        self.canvas.bind_all("<Key-space>",
                             lambda e: self.canvas.yview_scroll(1, "pages"))
        self.canvas.bind_all("<Next>",
                             lambda e: self.canvas.yview_scroll(1, "pages"))
        self.canvas.bind_all("<Prior>",
                             lambda e: self.canvas.yview_scroll(-1, "pages"))
        # Binding <MouseWheel>" does nothing, either on the root or the canvas
        self.canvas.bind_all("<Button-5>",   # Linux scroll down
                             lambda e: self.canvas.yview_scroll(1, "units"))
        self.canvas.bind_all("<Button-4>",   # Linux scroll up
                             lambda e: self.canvas.yview_scroll(-1, "units"))

        container.pack(fill="both", expand=True)
        self.canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        self.update_refresh_label()

        # Poll looking for changes
        self.root.after(CHANGE_CHECK_INTERVAL, self.check_for_changes)

        # Prepare for downloading images
        self.executor = ThreadPoolExecutor(max_workers=6)
        self.imgqueue = queue.Queue()
        self.root.after(200, self.poll_images)

    def canvas_configure(self, e):
        # Make the scrollable frame exactly as wide as the visible canvas
        self.canvas.itemconfigure(self.canvas_window, width=e.width)
        # Re-wrap every post for the new width
        for id, label in self.postlabels.items():
            self.set_wrap(label, self.indents[id])

    def set_wrap(self, label, indent):
        avail = self.canvas.winfo_width() - indent - 20   # 20 = slack for padding
        label.config(wraplength=max(100, avail))

    def place_post(self, id, indent, row):
        self.indents[id] = indent
        self.postframes[id].grid(row=row, column=0, sticky='WE',
                                 padx=(indent, 0), pady=5)
        self.set_wrap(self.postlabels[id], indent)

    def add_new_post(self, status, indent=0, bannercolors=None):
        # Sometimes created_at is already a datetime, sometimes a string
        if isinstance(status['created_at'], datetime):
            posttime = status['created_at']
        else:
            posttime = dateutil.parser.parse(status['created_at'])

        postframe = tk.Frame(self.scrollable_frame, bg=SFBACKGROUND)
        if bannercolors:
            authorbg, authorfg = bannercolors
        else:
            authorfg = 'black'
            authorbg = AUTHORBACKGROUND
        authorname = self.post_author(status)
        # print("Adding entry from", authorname)
        authorlabel = tk.Label(postframe, bg=authorbg, fg=authorfg,
                               font=('Sans 11 bold'),
                               anchor="w", justify=tk.LEFT,
                               text=authorname + "         "
                                 + posttime.astimezone().strftime(SIMPLETIMEFMT))
        postlabel = tk.Label(postframe, bg=POSTBACKGROUND,
                             anchor="w", justify=tk.LEFT,
                             # wraplength=LABEL_WIDTH,
                             text=self.post_text(status))

        authorlabel.grid(row=0, column=0, sticky='WENS')
        postlabel.grid(row=1, column=0, sticky='WENS')
        self.postframes[status['id']] = postframe
        self.postlabels[status['id']] = postlabel
        self.place_post(status['id'], indent, len(self.postframes))

        # Add images, if any
        if status['media_attachments']:
            imgframe = tk.Frame(postframe)
            for attachment in status['media_attachments']:
                imgfilename = os.path.join(CACHEDIR,
                                           self.url_to_filename(
                                               attachment['preview_url']))
                if os.path.exists(imgfilename):
                    self.add_preview_image(imgfilename, imgframe)
                else:
                    print("Requesting", attachment['preview_url'],
                          '->', imgfilename)
                    if attachment['preview_url']:
                        self.executor.submit(self.fetch_image,
                                             attachment['preview_url'],
                                             imgfilename, imgframe)

            imgframe.grid(row=2, column=0)

        # Add at the end of the list.
        # The padx=0 in the next line doesn't help, there's still big padding
        # at the right edge of the scrollable frame
        postframe.grid(row=len(self.postframes), column=0, sticky='WENS',
                       padx=0, pady=5)
        self.postframes[status['id']] = postframe

        # self.root.update_idletasks()

    def check_for_changes(self):
        """Have there been any updates since the last check?
        """
        print("Checking for changes...")
        self.root.after(CHANGE_CHECK_INTERVAL, self.check_for_changes)

        if not self.posts_seen or not self.root_status:
            print("First time, because:", bool(self.posts_seen),
                  bool(self.root_status))
            return

        # If we already know there have been changes, no need to keep polling
        if self.has_changed:
            print("Already know there are changes")
            return

        conversation = mastodon.status_context(self.root_status)
        num_new = 0
        for post in conversation['descendants']:
            if post['id'] not in self.posts_seen:
                num_new += 1

        self.update_refresh_label(num_new, updated=False)

        if num_new:
            self.has_changed = True
            print("Something has changed in the conversation!")
            return True

        # They were all previously seen
        # XXX Note, this won't see edited statuses.
        print("No new changes in the conversation")
        return False

    def show_discussion(self):
        """Add the discussion to a tree, and then add tree entries
           to the thread window.
        """
        num_old_entries = len(self.postframes)
        print("Number of old entries:", num_old_entries)

        if not self.root_status:
            self.root_status = mastodon.status(self.root_status_id)

        # Save the last stati in a JSON file: helpful for debugging.
        jsonfile = os.path.join(CACHEDIR, 'post%s.json' % self.root_status_id)
        with open(jsonfile, 'w') as jfp:
            json.dump(self.root_status, jfp, indent=4, default=str)
            print("wrote to", jsonfile)

        jsonfile = os.path.join(CACHEDIR, 'convo%s.json' % self.root_status_id)
        conversation = mastodon.status_context(self.root_status)
        self.has_changed = False
        self.posts_seen = []

        with open(jsonfile, 'w') as jfp:
            json.dump(conversation, jfp, indent=4, default=str)
            print("wrote conversation to", jsonfile)

        # Are there any ancestors?
        # if len(conversation["ancestors"]) > 0:
        #    status = conversation["ancestors"][0]
        #    status_id = status["id"]
        #    conversation = mastodon.status_context(status_id)

        # Did the number of entries change?
        # The -1 is because old_entries includes the original post,
        # which mastodon.status_context() doesn't include.
        print("Number of new entries:", len(conversation['descendants']))
        if len(conversation['descendants']) <= num_old_entries - 1:
            print("Nothing changed, whew!")
            return

        print("Conversation changed! from %d to %d entries"
              % (num_old_entries, len(conversation) + 1))

        # First save the conversation as a tree,
        # so statuses can be displayed in depth-first order.
        # Start with the top parent.
        tree = Tree()
        tree.create_node("Data Node", self.root_status["id"],
                         data=self.root_status)

        # For testing, it helps to limit the number of entries
        num_entries = 0
        MAX_ENTRIES = 0
        num_new_posts = 0
        for status in conversation["descendants"]:
            self.posts_seen.append(status["id"])
            try:
                tree.create_node("Data Node", status["id"],
                                 data=status,
                                 parent=status["in_reply_to_id"])
                if MAX_ENTRIES and num_entries > MAX_ENTRIES:
                    break
                num_entries += 1
            except Exception as e:
                # If a parent node is missing
                print("Problem adding node to the tree:", e)
                # saved_statuses.append(status)

        # tree.show()

        # Need to re-do the grid.
        # Tk doesn't have a way of inserting widgets between other widgets,
        # so apparently the only way is to clear the grid and start over.
        for widget in self.scrollable_frame.children.values():
            widget.grid_forget()

        # Depth-first traversal:
        for id in tree.expand_tree():
            indent = 30 * tree.depth(tree[id])

            # tree[id] is type <class 'treelib.node.Node'>
            # use tag to get to the text in it
            # print("id", id, "content", tree[id].tag, "type", type(tree[id]))
            try:
                if id in self.postframes:
                    # print("Re-adding old post", id)

                    # Change the color of the old author label
                    authorlabel = self.postframes[id].winfo_children()[0]
                    authorlabel.configure(bg=AUTHORBACKGROUND, fg='black')

                    self.place_post(id, indent,
                                    self.scrollable_frame.grid_size()[1])
                else:
                    # print("Adding new post", id)
                    # Indent according to depth in the thread
                    self.add_new_post(tree[id].data, indent=indent,
                                      bannercolors=(HIGHLIGHT_BG, HIGHLIGHT_FG))
                    num_new_posts += 1
            except RuntimeError as e:
                print("Couldn't add_new_post for", id, "because:", e)

        self.update_refresh_label(num_new_posts)
        print("Disabling refresh button")
        self.refresh_button["state"] = "disabled"

    @staticmethod
    def url_to_filename(url):
        # return BADCHARS.sub('', url)
        return hashlib.sha1(url.encode()).hexdigest() + '.img'

    def add_preview_image(self, imgfilename, imgframe):
        # print("Trying to show", imgfilename)
        image = Image.open(imgfilename)
        photoimage = ImageTk.PhotoImage(image)
        self.images.append(photoimage)
        imagelabel = tk.Label(imgframe, image=photoimage)
        imagelabel.pack()

    @staticmethod
    def clean_html_crap(htmlcrap):
        """Mastodon status are full of crap like
           <p><span class="h-card" translate="no"><a href="USER_URL" class="u-url mention" rel="nofollow noopener" target="_blank">@<span>username</span></a></span>
           so remove anything between angle brackets ... which is frustrating
           because what if someone actually posts something involving
           angle brackets?
        """
        return BeautifulSoup(htmlcrap, features='lxml').text

    @staticmethod
    def post_text(status):
        return MastoThreadWin.clean_html_crap(status['content'])

    @staticmethod
    def post_author(status):
        return f"{status['account']['username']} ({status['account']['acct']})"

    def quit(self, e):
        self.root.destroy()
        self.clean_cache()
        sys.exit(0)

    def configure_scrollable(self, e):
        # print("configure_scrollable", e)
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def on_mousewheel(self, e):
        self.canvas.yview_scroll(int(-1*(event.delta/120)), "units")

    def show(self):
        self.root.mainloop()

    def update_refresh_label(self, num_new_posts=0, updated=True):
        if updated:
            self.last_updated = datetime.now()
        refresh_text = self.last_updated.strftime(SIMPLETIMEFMT)
        if num_new_posts:
            refresh_text = f'{refresh_text}    {num_new_posts} new messages'
            self.last_refreshed_label.configure(fg=HIGHLIGHT_FG, bg=HIGHLIGHT_BG)
        else:
            self.last_refreshed_label.configure(fg=DEFAULT_FG, bg=DEFAULT_BG)
        self.last_refreshed_label.configure(text=refresh_text)
        if updated or not num_new_posts:
            self.refresh_button["state"] = "disabled"
        else:
            self.refresh_button["state"] = "normal"

    def refresh(self):
        self.show_discussion()

    def clean_cache(self):
        now = time.time()
        for f in os.listdir(CACHEDIR):
            try:
                fpath = os.path.join(CACHEDIR, f)
                howold = (now - os.path.getctime(fpath)) / 60 / 60 / 24
                if howold > DAYS_IN_CACHE:
                    print("Deleting", fpath, file=sys.stderr)
                    os.unlink(fpath)
            except Exception as e:
                print("Problem cleaning up cachefile", fpath, ":", e)

    def fetch_image(self, url, imgfilename, imgframe):
        # runs in a worker thread: no Tk calls here
        try:
            r = requests.get(url, timeout=20)
            r.raise_for_status()
            if not r.headers.get('Content-Type', '').startswith('image/'):
                raise ValueError("Content-Type "
                                 + r.headers.get('Content-Type', '?'))
            tmp = imgfilename + '.part'
            with open(tmp, 'wb') as fp:
                fp.write(r.content)
            os.rename(tmp, imgfilename)  # atomic, so no half-written cache files
            self.imgqueue.put((imgfilename, imgframe))
        except Exception as e:
            print("Image download failed:", url, e)

    def poll_images(self):
        try:
            while True:
                imgfilename, imgframe = self.imgqueue.get_nowait()
                self.add_preview_image(imgfilename, imgframe)
        except queue.Empty:
            pass
        self.root.after(200, self.poll_images)


def Usage(exitcode=0):
    print("Usage: mastothread THREAD_ID")
    print()
    print("The thread ID is the numeric ID tacked on at the end of the URL")
    print("you see in the Mastodon link")
    print()
    print("Requires ~/.config/mastothread including these two lines:")
    print("SERVER = https://your-server-url")
    print("ACCESS_TOKEN = your-access-token")
    sys.exit(exitcode)


if __name__ == '__main__':
    if len(sys.argv) <= 1 or sys.argv[1] == '-h' or sys.argv[1] == '--help':
        Usage()

    threadwin = MastoThreadWin(sys.argv[1])

    threadwin.show_discussion()

    threadwin.show()
