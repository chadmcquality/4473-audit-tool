"""
DIAGNOSTIC SCRIPT - run this locally on your PC.

This does NOT send anything over the internet. It only reads a PDF on your
computer and writes the extracted text to a .txt file next to it, so you can
review/redact it yourself before sharing anything with Claude.

USAGE:
    python diagnose_4473.py "C:\path\to\a_real_4473.pdf"

OUTPUT:
    Creates "diagnostic_output.txt" in the same folder as this script,
    containing the raw text Python can read from each page.

IMPORTANT: This output WILL contain the real customer's name, address, SSN,
etc. (whatever is on the actual form). Open the .txt file yourself first and
manually redact/replace any real PII with placeholders (e.g. replace the real
name with "JOHN Q SAMPLE") before pasting it back into the chat. We only need
to see the LABELS and LAYOUT, not the real data.
"""

import sys
import pdfplumber

def main():
    if len(sys.argv) < 2:
        print("Usage: python diagnose_4473.py \"C:\\path\\to\\file.pdf\"")
        return

    pdf_path = sys.argv[1]
    output_path = "diagnostic_output.txt"

    with open(output_path, "w", encoding="utf-8") as out:
        with pdfplumber.open(pdf_path) as pdf:
            out.write(f"Total pages: {len(pdf.pages)}\n\n")
            for i, page in enumerate(pdf.pages, start=1):
                out.write(f"\n{'='*20} PAGE {i} {'='*20}\n")
                text = page.extract_text()
                out.write(text if text else "[NO TEXT EXTRACTED - this page may be an image]")
                out.write("\n")

                out.write(f"\n--- TABLES ON PAGE {i} ---\n")
                tables = page.extract_tables()
                if not tables:
                    out.write("[no tables detected]\n")
                for t_idx, table in enumerate(tables):
                    out.write(f"\nTable {t_idx + 1}:\n")
                    for row in table:
                        out.write(str(row) + "\n")

    print(f"Done. Output written to: {output_path}")
    print("IMPORTANT: Open that file and redact any real customer info before sharing it.")

if __name__ == "__main__":
    main()
