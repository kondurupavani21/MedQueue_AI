from PIL import Image, ImageDraw
import pytesseract

pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

image = Image.new("RGB", (1200, 300), "white")
draw = ImageDraw.Draw(image)
draw.text(
    (40, 60),
    "Patient: Test Patient\nMedicine: Metformin 500 mg\nDate: 10-12-2026",
    fill="black",
)

result = pytesseract.image_to_string(image, lang="eng")

print("OCR TEST RESULT:")
print(result)
