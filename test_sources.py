"""Checks the lyrics parsers and matching, without the internet. Run: python test_sources.py"""
from sources import clean, combine, drift, estimate, fetch, matches, parse_krc, parse_lrc, parse_ttml, parse_yrc

ttml = ('<tt xmlns="http://www.w3.org/ns/ttml"><body><p begin="0:27.000" end="0:29.000">'
        '<span begin="0:27.000" end="0:27.500">I</span> <span begin="0:27.500" end="0:28.000">e</span>'
        '<span begin="0:28.000" end="0:29.000">nough</span></p></body></tt>')
assert parse_ttml(ttml) == [(27.0, 29.0, [(27.0, 0.5, "I "), (27.5, 0.5, "e"), (28.0, 1.0, "nough")])]
assert parse_yrc('{"t":0}\n[1000,900](1000,400,0)Hi (1400,500,0)(oh)') == [
    (1.0, 1.9, [(1.0, 0.4, "Hi "), (1.4, 0.5, "(oh)")])]
assert parse_lrc("[00:01.50] a\n[00:03.00] b")[0] == (1.5, 3.0, [(1.5, 0, "a")])
assert parse_lrc("") == []
assert parse_krc("[ti:x]\n[1000,900]<0,400,0>Hi <400,500,0>yo") == [(1.0, 1.9, [(1.0, 0.4, "Hi "), (1.4, 0.5, "yo")])]
words = estimate(parse_lrc("[00:01.00] ab cd\n[00:09.00] x"))[0][2]
assert [w[2] for w in words] == ["ab ", "cd"] and words[0][0] == 1.0 and words[1][0] > 1.0
assert clean("Raindance (feat. Tems)") == "Raindance" and clean("Song - 2011 Remaster") == "Song"
hits = [("Song (Remix)", "A", 100), ("Song", "A", 106), ("Song", "B", 106)]
assert matches(hits, "Song", "A", 100, lambda h: h) == [hits[1], hits[0]]
early = [(n * 3.0, n * 3 + 2.0, [(n * 3.0, 1, f"line number {n}")]) for n in range(6)]
late = [(s + .4, e + .4, [(s + .4, 1, w[0][2])]) for s, e, w in early]
assert round(drift(early, late), 2) == .4
lines, source = combine({"netease": late, "lrclib": early, "kugou": early})
assert source == "netease" and round(lines[1][0], 2) == 3.0
assert fetch("Advertisement", "", 30) == ([], "none")
print("ok")
