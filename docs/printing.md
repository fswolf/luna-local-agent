# Printing

Luna can print a whole file on a printer: "print the security report",
"print ~/Documents/timetable.pdf on the office printer". If you only give
a name, she finds the file first. It's a plugin, off until you switch it on:

```
/printer on           her print_file tool appears
/printer off          it goes
/printer              the printers here, and which is the usual one
```

```json
"printer": {
    "enabled": false,
    "printer": ""
}
```

`printer` is the one to use. Empty means the computer's usual printer.

## What asks

- **Your own conversation:** a popup every time, with the file and the
  printer. "Yes to all" doesn't cover printing.
- **A phone or tablet station:** the same question, on its screen.
- **Discord:** asks the way the Discord plugin is set (straight through,
  at the desk, or as a message in Discord).
- **A scheduled job:** prints without asking. You said yes when you
  scheduled it. `print_file` is in the scheduler's default `job_tools`;
  if you've set your own `job_tools`, add it there.
- **Stream chat:** can't print.

The file has to be somewhere Luna may read: under your home folder, not
keys or credentials.

## What prints

The whole document, one copy. How a file gets to the printer depends on
the computer:

| File | Linux and macOS | Windows |
|---|---|---|
| PDF, pictures | as it is (CUPS) | drawn on the printer by Luna |
| Text, code, markdown | as it is | through Notepad |
| Word, Excel, PowerPoint, LibreOffice files | made into a PDF by LibreOffice first | by the program that owns the file type (Word, Excel...) |
| Web pages (.html) | made into a PDF by Chrome or Chromium, else LibreOffice | made into a PDF by Edge |

A type that nothing on the computer can print gets a plain answer
("Can't print .dwg files here"), not a silent failure.

After sending, Luna reads the print queue back. A printer that's paused,
out of paper or offline is said, so she never says "printed" about a job
stuck in the queue.

## Setting up

- **Linux:** CUPS, which most desktops have (`lp` and `lpstat`). A network
  printer made in the last ten years usually needs no driver. For Word
  files, LibreOffice.
- **macOS:** nothing to install. LibreOffice for Word files.
- **Windows:** `pywin32` and `pypdfium2`, which the installer adds.
