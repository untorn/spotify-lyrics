# Spotify Lyrics

A karaoke window for Spotify on Windows. It shows the lyrics of whatever you're playing and lights up each word as it's sung, over a moving background made from the album's colours.

![Preview of the three styles: lyrics lighting up word by word](preview.webp)

## Three styles

Switch at the top right of the window, or press `V`. Your choice is remembered.

| Style | What you get |
| --- | --- |
| **Basic** | Just the lyrics on a plain dark page |
| **Normal** | The album cover, moving colours and effects on long notes |
| **Visualizer** | Normal, but the background is the album picture itself, soft and out of focus, and it lights up with the beat |

## Features

- **Word-by-word lyrics** that follow the song, including when you pause, skip or jump around
- **Long notes come alive**: an "ohhh" stretches, waves and throws off sparks for as long as it's held
- **A background made from the album cover**, which brightens with the singing
- **A progress bar shaped by the song**: taller bars mean more singing
- **High-resolution covers** when they can be found
- **No Spotify login, no API key and nothing extra to install** besides Python

## Getting started

You need Windows 10 or 11, the Spotify **desktop app**, and [Python 3.9 or newer](https://www.python.org/downloads/). While installing Python, tick **Add python.exe to PATH**.

1. Click **Code → Download ZIP** at the top of this page and unzip it.
2. Double-click **Start Lyrics.bat**.
3. Play something in Spotify.

To stop, just close the window.

## Controls

| Do this | To |
| --- | --- |
| Click a line, or the progress bar | Jump to that part of the song |
| Scroll or drag the lyrics | Look around; it returns to the song by itself |
| `Space`, or click the cover | Play or pause |
| `←` `→` | Move the lyrics earlier or later if they're off (remembered for each song) |
| `+` `-` | Make the text bigger or smaller |
| `V` | Switch style |
| `P` | Keep the window on top of others |
| `F` | Full screen |
| `Esc` | Go back to the current line |

## If something's wrong

- **"Play something in Spotify" stays on screen:** use the desktop app, not the website, and make sure a song is playing.
- **The lyrics are early or late:** press `←` or `→` until they match.
- **"No synced lyrics for this song":** none of the lyrics services has timed lyrics for it.
- **"Approximate word timing":** only line timing was found, so the timing of single words is a guess.
- **The Visualizer is off the beat:** it listens to what your PC plays. If a phone, TV or speaker plays the music instead, it works out the beat from Apple's 30-second preview of the song, which can be half a beat off. Songs without a preview follow the words.

## How it works

| File | What it does |
| --- | --- |
| `Start Lyrics.bat` | Starts the app |
| `lyrics.py` | Asks Windows what Spotify is playing, finds the lyrics and opens the window |
| `page.html` | The window itself |

Lyrics come from [Unison](https://unison.betterlyrics.org), [NetEase](https://music.163.com), [KuGou](https://www.kugou.com) and [LRCLIB](https://lrclib.net), and sharper covers from Apple's public music search. To look a song up, its title, artist and length are sent to those services. Everything else stays on your computer. The Visualizer reacts to all sound your PC plays, only while that style is on; nothing is recorded, and Apple's previews are only measured, never played.

This is a fan project and isn't connected to Spotify. The song and cover in the preview are made up.
