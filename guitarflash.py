#!/usr/bin/env python3

"""A program to help with practicing guitar.
   Can run a metronome, play notes, display guitar tablature for notes,
   and give several types of flashcard-style quiz.
   Copyright 2024-5 by Akkana: share and enjoy under the GPLv2 or later.
"""

# Uses sox play to play the notes/chords, so this script will probably
# only work on Linux.

# Under pipewire, you'll probably need pipewire-alsa and libsox-fmt-pulse
# as well as sox.

# Uses chord display code and fret notation adapted from
# https://www.101computing.net/guitar-chords-reader/

import subprocess
import random
import re
import argparse
import time
import xdg.BaseDirectory
import os, sys

try:
    import pyfiglet
except:
    print("pyfiglet isn't available: can't draw big chord names")

try:
    from rich import print as richprint
except ModuleNotFoundError:
    try:
        from termcolor import colored
    except ModuleNotFoundError:
        pass


# How many times to repeat each note or chord that's played
REPEAT_PLAY = 2


# A Python Dictionary matching chord names with "fret notation"
GUITAR_CHORDS = {
    "D": "xx0232",
    "A": "x02220",
    "E": "022100",
    "G": [ "320003", "320033"],
    "C": "x32010",
    "Am": "x02210",
    "Dm": "xx0231",
    "Em": "022000",

    "B": "x24442",
    "F": "133211",
    "miniF": "xx3211",
    "mini-F": "xx3211",
    "F#m": ["244222", "xx4675", "x0x675", "xx4222b2", "xxx321", "xxx111", "xxx231"],

    # barre chords
    "F": "x3321xb1",
    "F#": "244322b2",
    "Bm": "x24432b2",
    "Bsus2": "x24422b2",
    "Cm": [ "x35543b3", "xx554x" ],

    # 7s
    "Fmaj7": [ "xx3210", "x33210" ],
    "B7": [ "x21202", "022130" ],
    "D7": "xx0212",
    "Dmaj7": "xx0222",
    "Cmaj7": "x32000",
    "Em7": [ "xx2030", "022030" ],
    "G7": "320001",
    "E7": "020100",
    "A7": [ "x02020", "x02223" ],
    "Am7": "x02010",
    "C7": "x32310",

    # 6
    "F6": "13o2xx",
    "Em6": "022020",

    # "stuck 3-4 chords:
    "bigG": "32oo22",
    "rockG": "3xoo33",
    "Cadd9": [ "x32o33", "x32o3o" ],
    # A7sus4 and Dsus4 are in here too
    "Emin7": "022033",
    "Dadd11": "2xo233",
    "F69": "xx3233",

    # "sus" chords
    "Dsus2": "xx0230",
    "Dsus4": "xx0233",
    "Asus2": "x02200",
    "Asus4": "x02230",
    "A7sus4": "xo2233",
    "Esus2": "024400",
    "Esus4": "022200",

    # Some "slash" chords
    "G/B": [ "x20033", "x20003" ],
    "G6/B": "x20030",
    "D/F#": [ "200232", "2x023x" ],
    "G/F#": "2x0033",
    "C/G": [ "332010", "3x2010" ],
    "C/E": [ "032010", "xx2010" ],
    "C/B": "x22010",
    "Cadd2/B": "x20010",
    "A/E": "0x2220",
    "F/A": "x03211",
    "F/G": "3x321x",   # Can move this one up and down the neck
    "A11/E": "000000",
    "Fadd9": "xx3213",

    #  Harder slash chords
    # "A/C#": "x4222x",
    # "Am7/G": "3x2010",
    # "G/F": "1x0033",
    # "Am/F#": "2x2210",

    # Various weirdo chords used when trying to figure out Misalliance
    "G#": "133211b1",
    "F#m7": "242222b2",
    "Ab7": "xx1112",
    "G#7": "xx1112",
    "Ab7": "xx1112",
    "C#m": "xx2120",
    "C#7": "x32200",
    "Amaj7": ["x02120", "x03321", "x02210", "x01113"],
    "F#7": "242322b2",
    "F#6": ["211142b1", "x21302"],
    "C#m": "xx2120",

    # Needed for chordino's analysis of High Energy Groove
    "E6": "022120",
    "B6": "x21102",
    "Eb": "xx5343b3",
    "Emaj7": "021100",
    "Abm7": "131111b1",
}


# Chord groups that might need to be practiced at various levels
CHORD_GROUPS = {
    "beginner1": [ "D", "A", "E", "G" ],
    "beginner": [ "D", "A", "E", "G", "C", "Am", "Dm" ],
    "stuck34": [ "bigG", "rockG", "Cadd9", "Dsus4", "A7sus4",
                 # "Emin7", "Dadd11", "F69"
               ],
    "sus": [ "Dsus2", "Dsus4", "Asus2", "Asus4", "A7sus4", "Esus2", "Esus4" ],
    "7": [ "G7", "B7", "E7", "A7", "C7",
           # "Fmaj7", "D7", "Dmaj7"
         ],
    "slash": [ "G/B", "G6/B", "D/F#", "G/F#", "C/G", "C/E", "C/B",
               "Cadd2/B", "A/E", "D/A", "F/A",
               # "A/C#", "Am7/G", "G/F", "Am/F#",
             ]
}


# Notes must start with C: in sox, A2 is higher than C2
# so a scale goes C2, D2 ... G2, A2, B2, C2, D3 ...
# Use sharps rather than flats for the notes.
basicnotes = [ "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B" ]
ALLNOTES = [ note + '2' for note in basicnotes ] + \
           [ note + '3' for note in basicnotes ] + \
           [ note + '4' for note in basicnotes ]

GUITAR_STRINGS = [ "E2", "A2", "D3", "G3", "B3", "E4" ]

#
# Build the individual note dictionary.
# Keys are note names ("A2"), values are (string, fret) pairs.
# The string number is 0 for low E2, 5 for high E4,
# NOT standard guitar string numbering that starts at the high string.
#
NOTE2STRING = {}    # will be filled by initialize()

# The 4th and 5th in various keys
PROGRESSIONS = {
    'c': [ 'f', 'g' ],
    'a': [ 'd', 'e' ],
    'e': [ 'a', 'b' ],
    'g': [ 'c', 'd' ],
}


# How slowly to "strum" a chord
DELAY_BETWEEN_STRINGS = .06

# Under pulseaudio, 1 was a reasonable starting volume,
# but under pipewire, it needs to be more like .08.
Volume = .08

Metroproc = None


def initialize():
    random.seed()

    for stringno, note in enumerate(GUITAR_STRINGS):
        fret = 0
        NOTE2STRING[note] = (stringno, 0)
        while True:
            note = up_one_semitone(note)
            fret += 1

            # We're done with this string if the new note equals the base
            # note (fret 0) on the next string,
            # OR if this is the last string and we've done enough frets.
            if stringno < len(GUITAR_STRINGS) - 1:
                if note == GUITAR_STRINGS[stringno+1]:
                    break

            else:    # last string
                if fret > 4:
                    break

            # If neither of those two conditions was satisfied,
            # stay on this string and add the note.
            NOTE2STRING[note] = (stringno, fret)


def all_chords_iter():
    for chord in GUITAR_CHORDS:
        fretboard = GUITAR_CHORDS[chord]
        if isinstance(fretboard, str):
            yield chord, fretboard
        else:
            for fr in fretboard:
                yield chord, fr


def up_one_semitone(note):
    """Given a note like "C2", return the designation
       for one semitone higher, "C#2"
    """
    noteletter = note[0]      # "C"
    noteoctave = note[-1]     # '2'

    # Is it already sharp?
    if note[1] == '#':
        if noteletter == 'G':
            return 'A' + noteoctave
        return chr(ord(noteletter) + 1) + noteoctave

    # Okay, not sharp.

    # Special case: B->C is where the octave number changes,
    # and B can't be sharpened, so return C of the next octave
    if noteletter == 'B':
        return 'C%d' % (int(noteoctave) + 1)

    # E is the other note that can't be sharpened.
    if noteletter == 'E':
        return 'F' + noteoctave

    # Sharpen the current note in the same octave
    return noteletter + "#" + noteoctave


def fretboard_to_note(stringbase, fret):
    stringnote = ALLNOTES.index(stringbase)
    # print("string", stringbase, "fret", fret,
    #       "->", ALLNOTES[stringnote + fret])
    return ALLNOTES[stringnote + fret]


def chord_to_notes(chord_tab):
    """From "xx0232", return list of notes like ['D3', 'A3', 'D4', 'F#4']
       Use '' for strings that are muted ('x').
    """
    chord_notes = []
    for stringno, string_fret in enumerate(chord_tab):
        if string_fret == 'x' or string_fret == ' ':
            # chord_notes.append('')
            continue
        # In this notation, a barre goes at the end, e.g. 'b1'
        # so when we see a b, we're done
        if string_fret == 'b':
            break
        if string_fret == 'o':
            string_fret = '0'
        chord_notes.append(fretboard_to_note(GUITAR_STRINGS[stringno],
                                             int(string_fret, 16)))
    return chord_notes


def display_note(note):
    """Use NOTE2STRING to display notes as tablature.
    """
    stringno, fret = NOTE2STRING[note]
    # print("string", stringno+1, "fret", fret)

    line = ''

    # Display the nut
    for stringNo in range(6):
        if stringno == stringNo and fret == 0:
            line += ' O'
        else:
            line += ' -'
    print(line)

    if fret > 5:
        maxfret = fret
    else:
        maxfret = 5

    for fretNo in range(1, maxfret):
        line = ""
        for stringNo in range(6):
            if stringno == stringNo and fret == fretNo:
                line += " #"
            else:
                line += " |"
        print(line)


LEGAL_FRET_CHARS = 'oO0xX0123456789abcde-'

def is_fret_notation(ch):
    if len(ch) != 6:
        if len(ch) != 8 or ch[-2] != 'b' or not ch[-1].isdigit():
            return False
    for c in ch[:6]:
        if c not in LEGAL_FRET_CHARS:
            return False
    return True


def chord_to_string(chord):
    """Given a chord name like 'Am', return a string showing a tablature for it.
       Can also expand fret notation like 'xx0232'.
       If there are multiple fingerings, show them all.
    """
    # print("chord_to_string", chord)

    if is_fret_notation(chord):
        fret_notation = chord
        chord = None
    else:
        try:
            fret_notation = GUITAR_CHORDS[chord]

            # If there are multiple fingerings, display the first one
            if type(fret_notation) is not str and \
               hasattr(fret_notation, "__getitem__"):
                fret_notation = fret_notation[0]

        except KeyError:
            print("Don't know the", chord, "chord", file=sys.stderr)
            return

    if chord:
        return f"  {chord}\n" + fret_notation_to_diagram(fret_notation)
    else:
        return fret_notation_to_diagram(fret_notation)


MIN_FRETS_DISPLAYED = 5
DOTS_AT = [3, 5, 7, 9, 12]

def fret_notation_to_diagram(fret_notation):
    """Translate shorthand notation like 'x00221' to a full ASCII chord diagram.
       Digits can be hex so they can go up to fret 16.
    """

    # If it's a barre chord, it should have something like 'b1' tacked on.
    if len(fret_notation) > 6 and \
       fret_notation[-2] == 'b' and fret_notation[-1].isdigit():
        barre = int(fret_notation[-1])
        fret_notation = fret_notation[:-2]
    else:
        barre = None

    nut = " "
    for string in fret_notation:
        if string == "x":
            nut += " x"  # x means don't play this string
        else:
            nut += " _"
    retstr = '%s\n' % nut

    frets_displayed = MIN_FRETS_DISPLAYED
    for ch in fret_notation[:6]:
        if ch not in 'xo0':
            try:
                fretnum = int(ch, 16)
                frets_displayed = max(frets_displayed, fretnum)
            except ValueError:
                print("invalid character '%s' in '%s'" % (ch, fret_notation))

    # If the number of frets displayed is just below the double-dot at 12,
    # show the double-dot to make fingering easier.
    # print(f"{frets_displayed=}")
    if frets_displayed == 11:
        frets_displayed = 12

    # Loop over the frets that need to be displayed, plus one
    # in case a note is just below one of the fret markers.
    for fret_number in range(1, frets_displayed+1):
        # First, any dots at the side of the frets
        if fret_number == barre:
            retstr += ' ' + '\u25A0' * 11 + '\n'
            continue
        if fret_number == 12:
            fret = '='
        elif fret_number in DOTS_AT:
            fret = '-'
        else:
            fret = ' '

        # Now for the strings
        for string in fret_notation:
            if string == '%x' % fret_number:
                # fret = fret + " O"
                # Various unicode blocks that could substitute.
                # None of them are particularly satisfying:
                # either they're too small, or they're big enough
                # but print as two characters wide.
                fret = fret + " \u2588"
                # fret = fret + " \u25A0"
                # fret = fret + " \u25CF"
            else:
                fret = fret + " |"
        retstr = '%s%s\n' % (retstr, fret)

    return retstr

def display_chord(chord):
    print(chord_to_string(chord))


CHORDS_PER_LINE = 5
INTERCHORD_SPACE = 4

def display_chords_compactly(chords):
    # print("display_chords_compactly:", chords)
    multichords = []

    frettings = []
    for ch in chords:
        try:
            if not isinstance(GUITAR_CHORDS[ch], str):
                multichords.append(ch)
                continue
        except KeyError:  # It's probably a string rep, not a chord name
            pass
        frettings.append(chord_to_string(ch).splitlines())

    if frettings:
        # print(len(frettings), "frettings:", frettings)
        numlines = max([len(fr) for fr in frettings])
        # for fretlines in frettings:
        #     print('\n'.join(fretlines))
        # print("numlines:", numlines)

        for i in range(numlines):
            for fretlines in frettings:
                if len(fretlines) > i:
                    print('%-16s' % fretlines[i], end='')
                else:
                    print('%-16s' % '', end='')
            print()

    for mch in multichords:
        print("\n%s options:" % (mch))
        display_chords_compactly(GUITAR_CHORDS[mch][:CHORDS_PER_LINE])


def play_chord(chordname, all_options=False):
    """Play a chord, specified by name like "Em".
      If a chord has options, play all of them one after another if all_options,
      else just play the first.
    """
    # Make a list of note lists
    notelists = []
    if type(GUITAR_CHORDS[chordname]) is list:
        if all_options:
            for notelist in GUITAR_CHORDS[chordname]:
                notelists.append(chord_to_notes(notelist))
        else:
            notelists = [ chord_to_notes(GUITAR_CHORDS[chordname][0]) ]
    else:
        notelists = [ chord_to_notes(GUITAR_CHORDS[chordname]) ]

    for chordnotes in notelists:
        args = [ "play", "-nq", "synth" ]
        # pl G2 pl B2 pl D3 pl G3 pl D4 pl G4 \
        #      delay 0 .05 .1 .15 .2 .25 remix - fade 0 4 .1 norm -1
        # Used to have "-t", "alsa",  between -nq and synth
        # which I think was needed under pulseaudio
        # but makes it fail under pipewire.
        # Also see note above about volume levels.

        # omit skipped strings
        chordnotes = [ note for note in chordnotes if note ]
        for note in chordnotes:
            args.append("pl")
            args.append(note)
        args.append("delay")
        delay = 0
        for ch in chordnotes:
            args.append(str(delay))
            delay += DELAY_BETWEEN_STRINGS
        args += [ "remix", "-",
                  "fade", "0", str(delay + 1.5), ".1",
                  "norm", "-1", "vol", str(Volume) ]
        # print(' '.join(args))
        subprocess.call(args)


def play_notes(notestr, delay=.6):
    """Play a sequence of notes, comma separated, e.g. "C1,C2,C3"
       with a single sox play command.
       Useful for testing.
    """
    notes = notestr.split(',')
    args = [ "play", "-nq", "synth" ]  # See notes above re pipewire/pulseaudio
    for note in notes:
        args.append("pl")
        args.append(note)
    args.append("delay")
    d = 0
    for note in notes:
        args.append(str(d))
        d += delay
    args += [ "remix", "-",
              "fade", "0", str(len(notes) * delay + 2), ".1",
              "norm", "-1", "vol", str(Volume) ]
    # print(' '.join(args))
    subprocess.call(args)


def start_metronome(bpm, duration=None):
    global Metroproc
    args = [ "play", "-nq", "-t", "alsa",
             "-c1", "synth", "0.004", "sine", "2000",
             "pad", str(60/bpm -.004),
             "repeat", str(bpm * duration) if duration else '-',
             "vol", str(Volume) ]
    print(args)
    Metroproc = subprocess.Popen(args, close_fds=True)


def stop_metronome():
    global Metroproc
    if not Metroproc:
        # print("Metronome isn't running")
        return
    print("Stopping metronome")
    Metroproc.kill()
    Metroproc = None


def sanity_check_chords(chords):
    """Do all the indicated chords actually exist?
       Also expand shorthand like "beginner" or "7".
    """
    # print("Sanity checking chords:", chords)
    # goodchords is a list, not a set. That means you can specify a chord
    # multiple times if you want its flashcard to come up more often.
    goodchords = []
    badchords = set()
    for c in chords:
        if c in GUITAR_CHORDS:
            goodchords.append(c)
        elif c in CHORD_GROUPS:
            expandchords = sanity_check_chords(CHORD_GROUPS[c])
            for e in expandchords:
                goodchords.append(e)
        # Also accept specifiers like 020200
        elif is_fret_notation(c):
            goodchords.append(c)
        else:
            # Maybe it just wasn't capitalized?
            if c[0].islower() and c[0] in 'abcdefg':
                upc = c[0].upper() + c[1:]
                if upc in GUITAR_CHORDS:
                    goodchords.append(upc)
            # hack for mini-f/minif
            elif c.startswith('mini') and c[-1] in 'abcdefg':
                upc = c[:-1] + c[-1].upper()
                if upc in GUITAR_CHORDS:
                    goodchords.append(upc)
            else:
                badchords.add(c)

    if badchords:
        obscurechords = lookup_chords(badchords)
        for ch in obscurechords:
            badchords.remove(ch)
            GUITAR_CHORDS[ch] = []
            for fretting in obscurechords[ch]:
                fretnums = [x for x in fretting if x.isdigit() and x != '0']
                minfret = int(min(fretnums))
                maxfret = int(max(fretnums))
                if minfret < 5 and maxfret - minfret < 3:
                    # print("including", fretting)
                    GUITAR_CHORDS[ch].append(fretting)
                # else:
                #     print('skipping', fretting, "max/min frets", maxfret, minfret)
            # print("Setting GUITAR_CHORDS[", ch, "] to", GUITAR_CHORDS[ch])
            goodchords.append(ch)
        if badchords:
            print("Ignoring unsupported chords", ' '.join(badchords))
        # print("Using chords", goodchords)

    return goodchords


chords_complete = None

def lookup_chords(chordlist):
    global chords_complete
    if 'json' not in sys.modules:
        import json
    if not chords_complete:
        try:
            with open(os.path.expanduser('~/outsrc/chord-collection/chords.complete.json')) as fp:
                chords_complete = json.loads(fp.read())
                print("Don't know", ' '.join(chordlist),
                      ": looking up in chords.complete")
        except FileNotFoundError:
            return None
    chords_found = {}
    for chord in chordlist:
        if chord not in chords_complete:
            print(chord, "is not in chords_complete either")
            continue
        optionlist = []
        for option in chords_complete[chord]:
            # Don't include chords past fret 9: don't have a way to represent them
            if any(len(x) > 1 for x in option['positions']):
                continue
            optionlist.append(''.join(option['positions']))
        if optionlist:
            chords_found[chord] = optionlist
    return chords_found


def bigtext(s):
    if 'pyfiglet' in sys.modules:
        return pyfiglet.figlet_format(s)
    return "=== " + s


lastchord = None

def chord_flashcard(chords, metronome=None):
    """Run one chord flashcard"""

    global lastchord

    while True:
        chord = random.choice(chords)
        if chord == lastchord:
            continue
        lastchord = chord
        break

    print("\n\n\nchord:")
    print(bigtext(chord))

    time.sleep(2)
    for i in range(2):
        play_chord(chord)
    time.sleep(1)

    display_chord(chord)
    for i in range(REPEAT_PLAY):
        play_chord(chord)


def strip_numbers(s):
    """Strip trailing numbers, so F#3 becomes F#"""
    while s[-1].isdigit():
        s = s[:-1]
    return s


last_string = -1
last_fret = -1

def note_flashcards(numteststrings=None, numtestfrets=None):
    """Run a series of note flashcards.
       Eventually, record statistics and time.
    """
    tot_runs = 0
    num_correct = 0
    start_time = time.time()
    try:
        while True:
            correct, note = one_note_flashcard(numteststrings, numtestfrets)
            tot_runs += 1
            if correct:
                print_colortext_truefalse("Correct!", True)
                num_correct += 1
            else:
                print_colortext_truefalse("Sorry, it was %s" % note, False)

    except KeyboardInterrupt:
        elapsed_time = time.time() - start_time
        hours = elapsed_time // 3600
        minutes = (elapsed_time % 3600) // 60
        seconds = (elapsed_time % 3600) % 60
        if hours:
            timestr = '%d hours ' % hours
        else:
            timestr = ''
        if minutes:
            timestr += '%d minutes ' % minutes
        if seconds:
            timestr += '%d seconds' % seconds
        print("%d correct out of %d tries in %s" % (num_correct, tot_runs,
                                                    timestr))


def one_note_flashcard(numteststrings, numtestfrets):
    """Run one note flashcard round.
       teststrings: list, which strings can be tested (falsy allows all).
                    1 is the high E, 6 is low E.
       testfrets: list, which frets can be tested (falsy allows all).
       Display the fretboard, prompt the user and read the answer,
       then return True, note if correct, False, note if not.
    """
    global last_string, last_fret

    # Note: strings here are numbered starting with the low E string,
    # not the high E string, because that's how they're displayed.

    teststrings = list(range(1, 6))
    testfrets = list(range(1, 12))
    if numteststrings:
        teststrings = teststrings[:numteststrings]
    if numtestfrets:
        testfrets = testfrets[:numtestfrets]

    while True:
        string = random.choice(teststrings)
        fret = random.choice(testfrets)

        if string != last_string or fret != last_fret:
            break

    last_string = string
    last_fret = fret

    note = fretboard_to_note(GUITAR_STRINGS[string-1], int(fret))

    chordcode = ''
    for st in range(1, 7):
        if st == string:
            chordcode += '%1x' % fret
        else:
            chordcode += '0'

    print(fret_notation_to_diagram(chordcode))
    # I'm conflicted on whether to play the note.
    # It takes some time, so it messes up the timing stats if the user
    # is fast, and it means you can't play in a public area.
    # And someone with perfect pitch might end up using that as the cue
    # rather than the fret diagram, not that I'd know.
    # Probably best to leave it disabled.
    # play_notes(note)

    note = strip_numbers(note)
    print("Note? ", end='')
    notechoice = input().strip().upper()
    if notechoice == note:
        return True, note
    # If note is sharp, need to allow for the flat version too.
    # Unfortunately because of the upper() the flat is now a B
    if len(notechoice) > 1 and notechoice.endswith('B'):
        noteindex = basicnotes.index(note)
        note = (basicnotes[(noteindex+1) % len(basicnotes)][0] + 'b').upper()
        if notechoice == note:
            return True, note

    return False, note


def test_chord_progressions():
    keys = list(PROGRESSIONS.keys())
    print("Input the fourth and fifth for each key:")
    while True:
        key = random.choice(keys)
        print("%s: " % key, end='')
        sys.stdout.flush()
        chords = re.split(r'[\s,]+', input())
        chords = [ c.lower() for c in chords ]
        if chords == PROGRESSIONS[key]:
            print("Correct!")
        else:
            print("Sorry, no, it's %s" % ' '.join(PROGRESSIONS[key]))


def chords_with_notes(notes):
    """Notes is a string of letters like A,F,C# etc.
       comma separated
    """
    notes = [ strip_numbers(n).upper() for n in notes.split(',') ]
    matches = []
    for chord, fretboard in all_chords_iter():
        chordnotes_detail = chord_to_notes(fretboard)
        chordnotes = [ strip_numbers(n) for n in chordnotes_detail ]
        # chordnotes is a list of strings like B2, D4 etc.
        # We only need to match the first note.
        # chordnotes = [ c[0].upper() if c else '' for c in chordnotes_detail ]
        # print("Trying chord", chord, fretboard, "notes:", chordnotes)
        all_notes_in = True
        for note in notes:
            if note not in chordnotes:
                all_notes_in = False
                break
        if all_notes_in:
            matches.append((chord, fretboard, chordnotes_detail, chordnotes))

    print("Chords with notes:", notes)
    for chord, fretboard, chordnotes_detail, chordnotes in matches:
        print(chord, "    ", fretboard, "    ", chordnotes_detail)
        print(fret_notation_to_diagram(fretboard))


def random_c_song(num_chords=None, delaysec=2, structure=None):
    """Play/print random chords chosen from the key of C:
       C Dm Em F G Am
       (Like the JustinGuitar "Dice Songwriting" lesson)
       Structure is a list of strings that functions
       like a rhyme scheme for chords.
       For example, [ "A", "A", "B", "A", "A", "B", "C", "B" ]
       will choose numchords chords (default 4) for the main part of the song
       and will play them twice; then a refrain of another numchords chords,
       then repeat that again, then a break, then the refrain again.
       Instead of single letters you can use words, like "verse,chorus"
       separated by commas or spaces.
       A string argument with no commas or spaces will be split
       into individual letters.
    """
    key_chords = [ "C", "Dm", "Em", "F", "G", "Am" ]

    if structure:
        if not num_chords:
            num_chords = 4
        if type(structure) is str:
            if ' ' in structure or ',' in structure:
                structure = re.split(r'[\s,]+', structure)
                print("split by commas/spaces:", structure)
            else:
                structure = list(structure)
                print("split into list", structure)
        songstruct = {}
        for part in structure:
            if part in songstruct:
                continue
            songstruct[part] = []
            for i in range(num_chords):
                songstruct[part].append(random.choice(key_chords))
        print("Song structure:")
        from pprint import pprint
        pprint(songstruct)
        print(structure)

        for part in structure:
            for chord in songstruct[part]:
                print(chord, end=' ')
                sys.stdout.flush()
                play_chord(chord)
        print()
        return

    # Otherwise, just play random chords.
    if not num_chords:
        num_chords = 16
    for i in range(num_chords):
        chord = random.choice(key_chords)
        print(f"{chord} ", end='')
        sys.stdout.flush()
        play_chord(chord)
    print()


def print_colortext_truefalse(text, tf):
    """print text in green if tf is true, red if it's false,
       using termcolor or rich. If neither is available, just print.
    """
    if tf:
        color = 'green'
    else:
        color = 'red'
    if 'rich' in sys.modules:
        return richprint('[bold %s]%s' % (color, text),
                         '[bold white on %s]%s' % (color, ' ' * (30-len(text))))
    if 'termcolor' in sys.modules:
        return print(colored(text, color) + ' ' +
                     colored(' ' * (30-len(text)), color, attrs=["reverse"]))
    else:
        return print(text)


def read_config():
    """Look for GUITARFLASH env variable or ~/.config/guitarflash/*.conf
       for a list of chords to show.
       Return a list of chord name strings,
       defaulting to CHORD_GROUPS['beginner'].
       Chords are not unique; if a chord name repeats, it will be shown more.
       Suggested conf file name is $XDG_CONFIG_HOME/guitarflash/guitarflash.conf
       but you can have multiple files; everything matching
       $XDG_CONFIG_HOME/guitarflash/*.conf will be read.
    """
    if "GUITARFLASH" in os.environ:
        return os.environ["GUITARFLASH"].split()

    try:
        chords = []
        confdir = os.path.join(xdg.BaseDirectory.xdg_config_home,
                               "guitarflash")
        for conffile in os.listdir(confdir):
            if not conffile.endswith(".conf"):
                continue
            with open(os.path.join(confdir, conffile)) as fp:
                for line in fp:
                    chords += line.split()
        if chords:
            return chords
        print("Didn't find any chords in", confdir)
    except Exception as e:
        print("Exception finding conffiles; showing beginner chords")
        print(e)
        pass

    return CHORD_GROUPS['beginner']


if __name__ == '__main__':
    # test_main()

    parser = argparse.ArgumentParser(description="Guitar Flashcards")
    parser.add_argument('-c', "--chord_test", action="store_true",
                        help="Test the user on knowledge of chords.\n")
    parser.add_argument('-n', "--note_test", action="store_true",
                        help="Test the user on knowledge of individual notes\n"
                        "Optionally, pass #strings and #frets, -n 2 12")
    parser.add_argument('-p', "--play", action="store_true",
                        help="Play the specified chords. "
                             "If -a is specified, play all known variants, "
                             "otherwise play the first one listed")
    parser.add_argument('-a', "--allchords", action="store_true",
                         help="When playing chords, play all known variants")
    parser.add_argument('-P', "--progressions", action="store_true",
                        help="Test the user on chord progressions")
    parser.add_argument('-C', "--use-chords", default=None, action="store",
                        help="chords to use, comma or space separated "
                        "you can also specify them in "
                        "GUITARFLASH env variable or "
                        "XDG_CONFIG_HOME/guitarflash/*.conf")
    parser.add_argument("--notechords", action="store", default="",
                        help="Print chords containing the given notes, e.g. C,E,G#, comma separated"),
    parser.add_argument('-s', "--show-chords", default=False,
                        action="store", nargs='?',
                        help="Just print the chord charts, no flashcards")
    parser.add_argument('-m', "--bpm", "--metronome",
                        action="store", default=0, dest="bpm", type=int,
                        help='Metronome Beats per Minute')
    parser.add_argument('-v', "--volume",
                        action="store", default=-1, dest="volume", type=float,
                        help='Volume (a decimal, 1 = full volume: with pipewire you probably want something under .1)')
    parser.add_argument("--allow-sharps", action="store_true", default=False,
                        help="Include sharps in the notes to be tested")

    parser.add_argument("--csong", action="store_true", default=False,
                        help="Compose a random song in the key of C")
    parser.add_argument("--struct", action="store", default="",
                        help="Structure of the song to be composed, e.g. AABAB")

    args, rest = parser.parse_known_args(sys.argv[1:])
    if args.volume >= 0:
        Volume = args.volume

    # print("args:", args, "rest:", rest)

    if not args.chord_test and not args.note_test and not args.csong \
       and not args.show_chords and not args.play and not args.progressions \
       and not args.notechords:
        args.show_chords = True
        print("No command specified: defaulting to showing chords")

    initialize()

    if args.progressions:
        try:
            test_chord_progressions()
        except KeyboardInterrupt:
            sys.exit(0)

    if args.notechords:
        chords_with_notes(args.notechords)
        sys.exit(0)

    # Get a list of chords to use, otherwise, show just beginner chords
    if args.use_chords:
        chords = re.split(r"\s+|,", args.use_chords)
        for ch in rest:
            chords.append(ch)

    elif args.show_chords:
        if args.show_chords != True:
            chords = re.split(r"\s+|,", args.show_chords)
        else:
            chords = []
        for ch in rest:
            chords.append(ch)

    elif args.note_test:
        num_strings = 6
        num_frets = 12
        if len(rest):
            try:
                num_strings = int(rest[0])
                if len(rest) > 1:
                    num_frets = int(rest[1])
            except ValueError:
                print("Couldn't parse strings, frets arguments", rest)
                sys.exit(1)

        note_flashcards(num_strings, num_frets)
        sys.exit(0)

    elif args.play:
        chords = rest
    else:
        chords = read_config()

    chords = sanity_check_chords(chords)

    if not chords:
        if args.use_chords or args.show_chords or rest:
            print("No known chords specified")
            sys.exit(1)
        print("No known chords specified; defaulting to beginner chords")
        chords = CHORD_GROUPS['beginner']

    if args.csong:
        random_c_song(num_chords=4, delaysec=2, structure=args.struct)
            # XXX eventually other args should be settable too
        sys.exit(0)

    if args.play:
        print("Playing chords:", chords)
        # print("allchords:", args.allchords)
        try:
            for chord in chords:
                if not chord:
                    print("Don't know", chord)
                    continue
                if args.show_chords:
                    display_chord(chord)
                else:
                    print("\nPlaying:", chord)
                play_chord(chord, all_options=args.allchords)
                time.sleep(1)
        except KeyboardInterrupt:
            print("Bye!")
        sys.exit(0)

    # Just showing, no flashcard test?
    if args.show_chords:
        display_chords_compactly(chords)
        sys.exit(0)

    if args.bpm:
        start_metronome(args.bpm)

    try:
        while True:
            if args.chord_test:
                if random.randint(0, 1):
                    chord_flashcard(chords=chords)
            elif args.chord_test:
                chord_flashcard(chords=chords)

    except KeyboardInterrupt:
        print("Bye!")
        stop_metronome()
        sys.exit(0)

