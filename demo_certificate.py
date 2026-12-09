
import io
import qrcode
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib import colors
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader

# Demo certificate details
CERT_ID = "DEMO-2026-001"
VERIFY_URL = f"http://127.0.0.1:8000/verify/{CERT_ID}"

OUTPUT_FILE = "demo_certificate.pdf"

c = canvas.Canvas(OUTPUT_FILE, pagesize=A4)
width, height = A4

# Institution heading
c.setFont("Times-Bold", 18)
c.drawCentredString(width / 2, height - 45 * mm,
                    "SAMPLE INSTITUTE OF TECHNOLOGY")

c.setFont("Times-Roman", 11)
c.drawCentredString(
    width / 2, height - 55 * mm,
    "Affiliated to a State University - Bengaluru, Karnataka"
)

# Horizontal line
c.setLineWidth(1)
c.line(15 * mm, height - 62 * mm,
       width - 15 * mm, height - 62 * mm)

# Reference and date
c.setFont("Times-Roman", 11)
c.drawString(15 * mm, height - 77 * mm, f"Ref: {CERT_ID}")
c.drawRightString(width - 15 * mm, height - 77 * mm,
                  "Date: 23 November 2026")

# Certificate title
c.setFont("Times-Bold", 15)
c.drawCentredString(width / 2, height - 95 * mm,
                    "BONAFIDE CERTIFICATE")

# Certificate body
text = c.beginText(15 * mm, height - 113 * mm)
text.setFont("Times-Roman", 12)
text.setLeading(22)

lines = [
    "This is to certify that DEMO STUDENT, bearing Roll No.",
    "DEMO123, is a bonafide student of this institution,",
    "currently studying in the Third Year of B.E. in the",
    "Department of CSE DATA SCIENCE during the academic year",
    "2026-27.",
    "",
    "The student's conduct and character have been found",
    "satisfactory. This certificate is issued on the student's",
    "request for the purpose of Bank account / education loan."
]

for line in lines:
    text.textLine(line)

c.drawText(text)

# Demo verification stamp
c.setStrokeColor(colors.darkgreen)
c.setFillColor(colors.darkgreen)
c.roundRect(15 * mm, 49 * mm, 35 * mm, 9 * mm, 3 * mm)
c.setFont("Helvetica-Bold", 8)
c.drawCentredString(32.5 * mm, 52 * mm, "OTP VERIFIED")

# QR code
qr = qrcode.make(VERIFY_URL)
buffer = io.BytesIO()
qr.save(buffer, format="PNG")
buffer.seek(0)

c.drawImage(
    ImageReader(buffer),
    85 * mm, 35 * mm,
    width=25 * mm,
    height=25 * mm
)

# Verification information
c.setFillColor(colors.black)
c.setFont("Helvetica", 7)
c.drawString(115 * mm, 53 * mm, f"Certificate ID: {CERT_ID}")
c.drawString(115 * mm, 47 * mm, "Scan QR to verify certificate")

# Signature section
c.line(140 * mm, 48 * mm, 190 * mm, 48 * mm)
c.setFont("Times-Roman", 11)
c.drawCentredString(165 * mm, 40 * mm, "Principal / Registrar")
c.setFont("Times-Italic", 8)
c.drawCentredString(165 * mm, 34 * mm,
                    "(System generated - demo only)")

# Demo watermark/disclaimer
c.setFont("Helvetica-Bold", 8)
c.setFillColor(colors.red)
c.drawCentredString(
    width / 2, 15 * mm,
    "DEMO CERTIFICATE - NOT VALID FOR OFFICIAL USE"
)

c.save()

print(f"Demo certificate created: {OUTPUT_FILE}")
