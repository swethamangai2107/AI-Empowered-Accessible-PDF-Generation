from bs4 import BeautifulSoup

def set_html_lang(html, lang):
    soup = BeautifulSoup(html, "html.parser")
    html_tag = soup.find("html")
    if html_tag:
        html_tag["lang"] = lang
        return str(soup)
    else:
        # If no <html> tag, just wrap with one
        return f'<html lang="{lang}">{html}</html>'