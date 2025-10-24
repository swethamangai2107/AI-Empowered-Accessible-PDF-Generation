import mammoth
from bs4 import BeautifulSoup

TABLE_CSS = """
<style>
table, th, td {
  border: 1px solid #333;
  border-collapse: collapse;
}
th, td {
  padding: 8px;
}
</style>
"""

def docx_to_html(docx_path: str) -> str:
    """
    Converts a DOCX file to HTML and enhances tables with thead/th elements.
    """
    with open(docx_path, "rb") as docx_file:
        result = mammoth.convert_to_html(docx_file)

    html = result.value

    # Inject table CSS
    if "<head>" in html:
        html = html.replace("<head>", f"<head>{TABLE_CSS}", 1)
    else:
        html = TABLE_CSS + html

    # Enhance tables with <thead> and <th>
    soup = BeautifulSoup(html, "html.parser")
    for table in soup.find_all("table"):
        rows = table.find_all("tr")
        if rows:
            first_row = rows[0]
            thead = soup.new_tag("thead")
            header_row = soup.new_tag("tr")
            for cell in first_row.find_all("td"):
                th = soup.new_tag("th")
                th.string = cell.get_text()
                header_row.append(th)
            thead.append(header_row)
            first_row.decompose()  # remove original first row
            table.insert(0, thead)

    return str(soup)
