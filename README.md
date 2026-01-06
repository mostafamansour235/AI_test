# Push / Pull / Legs (PPL) PDF generator

This repo generates a **Push / Pull / Legs gym routine PDF** that includes:

- **An illustration** for each exercise (simple/generic, works offline)
- **A clickable GIF link + QR code** for each exercise
- **One alternative** exercise (with its own GIF link + QR)

Note: PDFs don’t reliably play animated GIFs inline, so the “GIFs” are provided as **links + QR codes**.

## Generate the PDF

```bash
pip3 install -r requirements.txt
python3 generate_ppl_pdf.py --out output/ppl_routine.pdf
```

The PDF will be created at `output/ppl_routine.pdf`.
