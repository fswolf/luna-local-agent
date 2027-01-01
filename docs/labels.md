# Labels

Luna can print labels: a few lines of text, a QR code, a barcode, or a mix,
drawn to fit the label that's loaded. "Print a label for the server rack
with a QR code to the wiki page", "three labels saying Sample 0042 with a
barcode". It's a plugin, off until you switch it on:

```
/labels on      her print_label tool appears
/labels off     it goes
/labels         the label printers set up
```

```json
"labels": {
    "enabled": false,
    "printers": {},
    "printer": "",
    "font": ""
}
```

It needs the `labels` extra from the installer (Pillow to draw, segno for
QR codes, brother_ql_next for a Brother on the network).

## Label printers

Each printer has the name she'll use for it, and one of three ways to reach
it:

```json
"printers": {
    "dymo":     {"system": "DYMO_LabelWriter_450", "size": "28x89mm"},
    "shipping": {"system": "Rollo", "size": "4x6in"},
    "brother":  {"brother": "192.168.0.50", "model": "QL-820NWB", "label": "62x29"},
    "zebra":    {"zpl": "192.168.0.60", "size": "2x1in", "dpi": 203}
}
```

- **system**: a printer the computer already prints to, by its name there
  (`lpstat -e` on Linux and macOS lists them). DYMO LabelWriters, Brother
  P-touch printers with Brother's driver, Zebras through LPrint, Rollo,
  Munbyn and other shipping-label printers. `size` is the label's size.
- **brother**: a Brother QL on the network (QL-710W, QL-720NW, QL-810W,
  QL-820NWB, QL-1110NWB and others), sent straight to it with no driver.
  `model` is the printer's model and `label` is Brother's name for the roll
  that's loaded: `62`, `62x29`, `29x90`, `d24` and so on (`/labels` lists
  them). An endless roll is cut to fit: narrow tape as long as the text
  needs, a wide roll like a normal label. `62red` prints black on the
  black-and-red roll of a QL-8xx.
- **zpl**: a Zebra, or any printer that understands ZPL (most barcode and
  shipping-label printers), sent straight to it. `dpi` is the printer's
  resolution: 203 for most, 300 for some.

`size` is across the print head first, then along it, in mm or inches. A
DYMO's address labels go in short side first, so they're `28x89mm`. A
shipping label is `4x6in`.

An address can carry a port (`192.168.0.60:6101`); 9100 is the usual one.

With several printers, `printer` says which to use when none is named, and
she can be asked for one by name ("on the zebra").

## What goes on a label

- **Text**: up to 8 lines, as big as fits.
- **A QR code**: a link, an ID, any text. On the left, with the text beside
  it.
- **A barcode**: Code 128, which most scanners read. Along the bottom.

Everything is drawn in whole printer dots, so QR codes and barcodes stay
sharp on a thermal head. If something won't fit legibly, she says so
instead of printing something unreadable.

## Asking first

Like [printing a file](printing.md), your own conversation asks first with
a popup: which printer, what's on it, how many. Discord and a station ask
their own way. A scheduled job prints without asking, since you said yes
when you scheduled it. Stream chat can't reach it.

A picture of the last label is kept in `labels/last.png` in her folder.

## Fonts

A bold system font (DejaVu Sans, Liberation Sans, Arial) is used. `font`
takes the path to any `.ttf` instead.
