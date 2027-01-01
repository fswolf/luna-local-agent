# Scanning

Luna can scan paper into a file: "scan this receipt", "scan the contract
in the feeder to ~/clients/joseph/contract.pdf". It's a plugin, off until
you switch it on, and it pairs with [Printing](printing.md):

```
/scanner on           her scan_document tool appears
/scanner off          it goes
/scanner              the scanners here, and where scans are saved
```

```json
"scanner": {
    "enabled": false,
    "folder": "~/Documents/Scans",
    "scanner": ""
}
```

`folder` is where a scan goes when its name has no folder of its own.
`scanner` is part of a scanner's name, for when there's more than one.
Empty uses the first one found.

## What it does

- **One page from the glass**, or **every page in the document feeder**,
  joined into one PDF.
- A PDF, or a picture when the name ends in `.png` or `.jpg`. A feeder's
  pages are always one PDF.
- No name gives a dated one (`scan-2026-12-31-104200.pdf`).
- It never overwrites: a second `receipt.pdf` is saved as `receipt (2).pdf`.
- 300 dpi, in colour when the scanner offers it.

A scan is a picture of the page. Luna can't read the words on it yet.

## What asks

- **Your own conversation:** a popup with where it's saved and "Put the
  page on the scanner's glass, then allow." Nothing scans until you allow
  it, so the popup is also your "ready".
- **A phone or tablet station:** the same question, on its screen.
- **Discord:** asks the way the Discord plugin is set.
- **A scheduled job:** scans without asking, into its own
  `job_write_dirs`, like any file a job writes. Add `scan_document` to the
  scheduler's `job_tools` for that.
- **Stream chat:** can't scan.

Scans are saved under your home folder only, the same places the file
tools can write.

## Setting up

- **Linux:** SANE (`scanimage`), with `sane-airscan` for network scanners.
  Most printer-scanners made since about 2015 are found on the network with
  no driver. Webcams show up in SANE's list too; they're skipped.
- **macOS:** `brew install sane-backends sane-airscan`.
- **Windows:** Windows' own scanning (WIA), through `pywin32`, which the
  installer adds. The glass only: the document feeder isn't supported on
  Windows yet.
