#!/usr/bin/env python3

"""Parse Los Alamos County's Legal Notices into a list of dicts.

The supposed "Newspaper of Record" no longer has an easily readable page
with legal notices. So this script now looks on the County website for
Proposed Ordinances and Requests for Proposal.
I haven't found a source for other items that appear in the paper legal
notices, like estate announcements and real estate liens.

Usage: losalamoslegals.py RSS_DIR WEB_URL
"""

from losalamosmtgs import html_head, rss_entry, RSS_DATE_FORMAT

import re
import sys, os
from datetime import datetime, date
from urllib.parse import urljoin
import json

import requests
from bs4 import BeautifulSoup

ORDINANCES_URL = ("https://www.losalamosnm.gov/Government/Municipal-Codes/"
       "Ordinances-Resolutions-Liquor-Licenses/Proposed-Ordinances")
HR = "=====HR====="

LEGAL_JSON = 'legal-notices.json'

RSS_DIR = os.path.expanduser("~/web/los-alamos-meetings")
WEB_URL = None

today = date.today()
todaystr = today.strftime('%Y-%m-%d')
curyear = today.year


def clean(s):
    return re.sub(r"\s+", " ", s.replace("\xa0", " ")).strip()


def parse_date(s):
    """Parse a date, returning a date object.
       Handles 'December 17, 2026', 'July16, 2026' (no space), '5/21/2026'.
    """
    s = clean(s)
    m = re.match(r"([A-Za-z]+)\s*(\d{1,2}),\s*(\d{4})", s)
    if m:
        return datetime.strptime(" ".join(m.groups()), "%B %d %Y").date()
    m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})", s)
    if m:
        return datetime.strptime("/".join(m.groups()), "%m/%d/%Y").date()
    return None


def page_lines(src):
    """Return (lines, base_url): one clean text line per block, hr's as HR,
    with each PDF link's URL stamped in as ' [[url]]'."""
    if src.startswith("http"):
        html = requests.get(src, timeout=30).text
    else:
        with open(src, encoding="utf-8", errors="replace") as f:
            html = f.read()
    soup = BeautifulSoup(html, "html.parser")
    main = soup.find(id="main-content") or soup
    base = src if src.startswith("http") else ORDINANCES_URL

    for hr in main.find_all("hr"):
        hr.replace_with("\n" + HR + "\n")
    for a in main.select("a.document[href]"):
        a.append(" [[%s]]" % urljoin(base, a["href"]))
    for tag in main.find_all(["p", "div", "br", "h1", "h2", "h3", "li"]):
        tag.insert_before("\n")
        tag.insert_after("\n")

    text = main.get_text("")        # no separator: inline tags stay joined
    return [l for l in (clean(x) for x in text.split("\n")) if l]


from pprint import pprint
def parse_one_notice(lines):
    rec = {"title": lines[0], "description": "", "link": None,
           "date": None, "adopted": None, "meeting": None}
    stop = re.compile(r"(?i)^(council of the|board of public utilities|by:|"
                      r"attest:|adopted this|full text|publication date)")

    for i, l in enumerate(lines):
        if re.match(r"(?i)incorporated county of los alamos .*ordinance", l):
            j = i + 1
            while j < len(lines) and not stop.match(lines[j]):
                j += 1
            rec["description"] = " ".join(lines[i + 1:j])
            break

    for l in lines:
        if l.startswith("Publication Date:"):
            rec["date"] = parse_date(l.split(":", 1)[1]).strftime('%Y-%m-%d')
        elif l.startswith("ADOPTED this"):
            m = re.search(r"this (\d+)\w* day of (\w+) (\d{4})", l)
            if m:
                rec["adopted"] = datetime.strptime(
                    " ".join(m.groups()), "%d %B %Y").strftime('%Y-%m-%d')
        elif "open meeting on" in l:
            m = re.search(r"open meeting on \w+, (\w+ \d+, \d{4})", l)
            if m:
                rec["meeting"] = parse_date(m.group(1)).strftime('%Y-%m-%d')

    # One notice has a stray extra link ahead of the real one: take the last.
    urls = re.findall(r"\[\[(.+?)\]\]", " ".join(lines))
    rec["link"] = urls[-1] if urls else None
    return rec


def fetch_ordinances(src=None):
    """Fetch recently proposed or passed ordinances for Los Alamos County
       Optional src argument is a cached file.
    """
    if not src:
        src = ORDINANCES_URL
    chunks, cur = [], []
    for l in page_lines(src):
        if l == HR:
            chunks.append(cur)
            cur = []
        else:
            cur.append(l)
    chunks.append(cur)
    ords = [parse_one_notice(c) for c in chunks
            if c and c[0].startswith("NOTICE OF")]
    ords.sort(key=lambda o: o['date'] if o['date'] else '%04d-01-01' % curyear,
              reverse=True)
    return ords


def fetch_RFPs(srcfile=None):
    """Return a list of open Requests for Proposal from Los Alamos County.
    """
    # The user-facing page,
    # https://losalamosnm.bonfirehub.com/portal/?tab=openOpportunities
    # requires javascript and has no non-JS equivalent.
    # But monitoring web traffic in Firefox's Network Developer Tools
    # reveals that it's calling this:
    if srcfile:
        with open('test/files/losalamos-RFPs.json') as fp:
            rfp_json = json.load(fp)
        if not rfp_json:
            print("Couldn't fetch JSON from", srcfile)
            return None
    else:
        RFP_URL = 'https://losalamosnm.bonfirehub.com/PublicPortal/getOpenPublicOpportunitiesSectionData'
        headers = { 'User-Agent': 'Mozilla/5.0' }
        response = requests.get(RFP_URL, headers=headers)
        rfp_json = response.json()
        if not rfp_json:
            print("Couldn't fetch JSON from", RFP_URL)
            return None

    departments = rfp_json['payload']['departments']
    rfpdic = rfp_json['payload']['projects']
    rfps = []
    for rfpid in rfpdic:
        rfp = rfpdic[rfpid]
        rfp['link'] = 'https://losalamosnm.bonfirehub.com/opportunities/%s' \
            % rfpid
        rfp['Department'] = departments[rfp['DepartmentID']]['DepartmentName']
        rfps.append(rfp)

    # Now a tricky part: RFPs have no record of when they were filed.
    # The only way is to detect which RFPs haven't been seen before,
    # and give them today's date.
    RFP_JSON = os.path.join(RSS_DIR, 'RFPs.json')
    try:
        with open(RFP_JSON) as RFPfp:
            old_RFPs = json.load(RFPfp)
    except FileNotFoundError:
        old_RFPs = []
    old_ids = [ rfp['ProjectID'] for rfp in old_RFPs ]
    for rfp in rfps:
        if rfp['ProjectID'] not in old_ids:
            print("Adding a date to RFP", rfp['ProjectName'])
            rfp['date'] = todaystr
    for rfp in rfps:
        if 'date' not in rfp:
            print("Eek!", rfp['ProjectName'],
                  "doesn't have a date; using today's")
            rfp['date'] = todaystr

    # Sort by close date, for viewing on the HTML page.
    # But the RSS should be re-sort by publish date.
    rfps.sort(key=lambda r: r['DateClose'], reverse=True)

    # and re-save the new JSON
    with open(RFP_JSON, 'w') as RFPfp:
        json.dump(rfps, RFPfp)

    # # then turn those JSON-legal strings into real dates
    # for rfp in rfps:
    #     print(rfp)
    #     rfp['date'] = datetime.strptime(rfp['date'], '%Y-%m-%d').date()

    return rfps


def merge_lists(rfps, ordinances):
    """Merge ords and rfps into one list, by date, most recent first.
       Both dates are YYYY-mm-dd strings.
    """
    legals = []
    ordi = 0
    rfpi = 0
    while True:
        # Compare next ordinance and RFP for date.
        # They both have a ['date'] member that's a date object.
        if rfpi >= len(rfps) and ordi >= len(ordinances):
            break
        if rfpi >= len(rfps):
            legals.append(ordinances[ordi])
            ordi += 1
            continue
        if ordi >= len(ordinances):
            legals.append(rfps[rfpi])
            rfpi += 1
            continue
        if ordinances[ordi]['date'] >= rfps[ordi]['date']:
            legals.append(ordinances[ordi])
            ordi += 1
            continue
        else:
            legals.append(rfps[rfpi])
            rfpi += 1
            continue

    return legals


def make_RSS_HTML_files(legals):
    # Open the new HTML
    legals_html = os.path.join(RSS_DIR, 'legal-notices.html')
    legals_rss = os.path.join(RSS_DIR, 'legal-notices.rss')

    # Temporary: include a notice that I think the service is back up
    working_again = """<p>
12/21/2026:<br>
I think I have Legal Notices working again, though there may still be
glitches to be worked out.
<p>
Note: not all the legal notices you see in the print version of the
LA Daily Post are accessible via web services any more.
Currently this service includes <a href="https://losalamosnm.bonfirehub.com/portal/?tab=openOpportunities">Requests for Proposal</a>
 and <a href="https://www.losalamosnm.gov/Government/Municipal-Codes/Ordinances-Resolutions-Liquor-Licenses/Proposed-Ordinances">County Ordinances</a>.
It's no longer possible to get the descriptions of RFPs (descriptions of
ordinances have never been easily available), so you have to click on the links
to find out more. Sorry!
"""

    with open(legals_html, 'w') as htmlfp, \
         open(legals_rss, 'w') as rssfp:
        print(html_head("Los Alamos County Legal Notices",
                        rsspage="legal-notices.rss"), file=htmlfp)
        print(f"""As of: {todaystr}\n
%s
<p>
<a href="about.html">About Los Alamos Meetings and Los Alamos Legal Notices (How to Use This Service)</a>
 ... <a href="{WEB_URL}legal-notices.rss">Los Alamos Legal Notices RSS Feed</a>.

""" % working_again, file=htmlfp)

    # Open the new RSS
        print(f"""<?xml version="1.0" encoding="iso-8859-1" ?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">

<channel>
   <title>Los Alamos County Legal Notices</title>
   <link>{WEB_URL}losalamosmeetings</link>
   <description>An Unofficial, Non-Sanctioned Listing of Los Alamos County Legal Notices, provided by Akkana Peck.</description>
   <language>en</language>
   <copyright>Public Domain</copyright>
   <ttl>14</ttl>
   <pubDate>{todaystr}</pubDate>
   <managingEditor>akk at shallowsky dot com (Akkana Peck)</managingEditor>
   <atom:link href="{WEB_URL}" rel="self" type="application/rss+xml" />
   <generator>losalamosmtgs</generator>
""",
              file=rssfp)

        for item in legals:
            # Date in the dictionary is "YY-mm-dd"
            # Need to reformat that as RSS_DATE_FORMAT.
            try:
                rssdatetime = datetime.strptime(item['date'], '%Y-%m-%d')
            except Exception as e:
                print("Couldn't understand JSON item date:", item['date'],
                      e, file=sys.stderr)
                rssdatetime = datetime.now()
            rssdatestimestr = rssdatetime.strftime(RSS_DATE_FORMAT)
            if 'ProjectName' in item:    # It's an RFP
                title = 'RFP: ' + item['ProjectName'],
                description = "<p>%s</p>" % title
            elif 'title' in item:        # It's an ordinance
                title = 'Ordinance: ' + item['title']
                description = "<p>%s</p>" % title

            description += """\n<p>Link: <a href="%s">%s</a></p>
<p>Posted: %s</p>""" % (item['link'], item['link'], rssdatestimestr)

            # Save the RSS entry
            print(rss_entry(title, description,
                            item['link'], item['link'],
                            rssdatestimestr),
                  file=rssfp)

            # Save the HTML
            print("<hr>", file=htmlfp)
            print("<h2>%s</h2>" % title, file=htmlfp)
            print("<p>%s</p>" % description, file=htmlfp)
            print("<p>Added:", item['date'], file=htmlfp)

        # Include the "I think this is working again" entry last
        print(rss_entry("Los Alamos Legals now pulling from County website",
                        '%s/legal-notices.html' % WEB_URL,
                        '%s/legal-notices.html' % WEB_URL,
                        'Sunday, 21 December 2026 15:52 GMT',
                        working_again), file=rssfp)

        # Close both files
        print("</channel>\n</rss>", file=rssfp)
        print("</body>\n</html>", file=htmlfp)

    print("Wrote to", legals_html, "and", legals_rss)
    print("Updated legal notices with", len(legals), "articles")


if __name__ == "__main__":
    """Fetch the latest ordinances and RFPs, and then update the HTML and RSS
    """
    if len(sys.argv) < 3:
        print("Usage: %s RSS_DIR WEB_URL" % os.path.basename(sys.argv[0]))
        sys.exit(1)

    RSS_DIR = sys.argv[1]
    if not os.path.exists(RSS_DIR):
        os.makedirs(RSS_DIR)

    WEB_URL = sys.argv[2]

    # For testing, make this True to use static files
    if False:
        ords = fetch_ordinances('test/files/losalamos-ordinances.html')
        rfps = fetch_RFPs('test/files/losalamos-RFPs.json')
    else:
        ords = fetch_ordinances()
        rfps = fetch_RFPs()

    legals = merge_lists(rfps, ords)
    legaljson = os.path.join(RSS_DIR, 'legals.json')
    with open(legaljson, 'w') as ofp:
        json.dump(legals, fp=ofp, indent=2)
        print(print("Dumped to", legaljson))

    make_RSS_HTML_files(legals)
