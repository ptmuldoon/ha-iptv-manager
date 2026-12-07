import pathlib
import sys

p = pathlib.Path(sys.argv[1])
text = p.read_text(encoding="utf-8")
out = "".join(c if ord(c) < 128 else "\\u%04x" % ord(c) for c in text)
p.write_text(out, encoding="ascii", newline="\n")
print("escaped", sum(1 for c in text if ord(c) >= 128), "characters")
