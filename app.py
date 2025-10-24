import os
import uuid
import threading
import time
import subprocess
from flask import (
    Flask, request, render_template, render_template_string,
    send_file, redirect, url_for, jsonify, session
)
from werkzeug.utils import secure_filename
from bs4 import BeautifulSoup
from functools import wraps

# Import your existing modules
from docx_to_html.converter import docx_to_html
from alt_text_generator.generator import add_alt_text_to_html
from link_rewriter.rewriter import rewrite_links_for_clarity
from language_detection.detector import detect_language
from language_detection.injector import set_html_lang

# -------------------- CONFIG --------------------
UPLOAD_FOLDER = 'uploads'
OUTPUT_FOLDER = 'output'
PDF_FOLDER = 'pdf'
ALLOWED_EXTENSIONS = {'docx'}

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)
os.makedirs(PDF_FOLDER, exist_ok=True)

progress_dict = {}  # task_id -> status/progress info

app = Flask(__name__, static_folder='frontend', template_folder='frontend')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.secret_key = 'your_secret_key'

# -------------------- UTILITIES --------------------
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def convert_html_to_pdf(html_path, pdf_path):
    try:
        subprocess.run(
            ['prince', '--pdf-profile=PDF/UA-1', '--tagged-pdf', html_path, '-o', pdf_path],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True
        )
        return True, ""
    except subprocess.CalledProcessError as e:
        return False, e.stderr.decode()

def inject_pdf_metadata(html, title, author, subject, keywords):
    soup = BeautifulSoup(html, "html.parser")
    if not soup.head:
        head = soup.new_tag("head")
        if soup.html:
            soup.html.insert(0, head)
        else:
            soup.insert(0, head)
    if not soup.head.title:
        soup.head.append(soup.new_tag("title"))
    soup.head.title.string = title

    def upsert_meta(name, content):
        tag = soup.head.find("meta", attrs={"name": name})
        if tag:
            tag["content"] = content
        else:
            meta = soup.new_tag("meta", attrs={"name": name, "content": content})
            soup.head.append(meta)

    upsert_meta("author", author)
    upsert_meta("subject", subject)
    upsert_meta("keywords", keywords)
    return str(soup)

def autolink_urls_and_emails(html):
    import re
    soup = BeautifulSoup(html, "html.parser")
    url_regex = re.compile(r'(?<!href=")(https?://[^\s"<>\]]+)', re.IGNORECASE)
    email_regex = re.compile(r'(?<!mailto:)(\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b)')

    for elem in soup.find_all(text=True):
        if elem.parent and elem.parent.name in ["a", "script", "style"]:
            continue
        orig = str(elem)
        with_email = email_regex.sub(r'<a href="mailto:\1">\1</a>', orig)
        with_url = url_regex.sub(r'<a href="\1">\1</a>', with_email)
        if with_url != orig:
            elem.replace_with(BeautifulSoup(with_url, "html.parser"))
    return str(soup)

# -------------------- DECORATOR --------------------
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('login_page'))
        return f(*args, **kwargs)
    return decorated_function

# -------------------- BACKGROUND PROCESS --------------------
def process_file_background(task_id, file_path, filename):
    try:
        progress_dict[task_id] = {'progress': 5}
        time.sleep(0.2)

        # Convert DOCX to HTML
        html_content = docx_to_html(file_path)
        progress_dict[task_id]['progress'] = 20
        time.sleep(0.2)

        # Check if DOCX has images
        soup_check = BeautifulSoup(html_content, "html.parser")
        has_images = bool(soup_check.find_all("img"))
        progress_dict[task_id]['has_images'] = has_images

        # Add AI-generated alt text only if images exist
        if has_images:
            html_content = add_alt_text_to_html(html_content, image_base_path=UPLOAD_FOLDER)

        progress_dict[task_id]['progress'] = 50
        time.sleep(0.2)

        # Rewrite unclear links
        html_content = rewrite_links_for_clarity(html_content)

        # Detect language
        plain_text = BeautifulSoup(html_content, "html.parser").get_text(separator=" ", strip=True)
        lang = detect_language(plain_text)
        html_content = set_html_lang(html_content, lang)

        # Autolink URLs and Emails
        html_content = autolink_urls_and_emails(html_content)

        # Inject PDF metadata
        html_content = inject_pdf_metadata(
            html_content,
            title=f"Accessible PDF for {filename}",
            author="Swetha Mangai",
            subject="AI Empowered Accessible PDF",
            keywords="Accessibility, AI, PDF, Python, PrinceXML"
        )

        # Store intermediate HTML for alt text editing
        progress_dict[task_id]['html_content'] = html_content
        progress_dict[task_id]['progress'] = 70
    except Exception as e:
        progress_dict[task_id]['progress'] = -1
        progress_dict[task_id]['error'] = str(e)

# -------------------- ROUTES --------------------
@app.route('/')
def welcome():
    return render_template('welcome.html')

@app.route('/home')
@login_required
def index():
    return render_template('index.html')

# -------------------- AUTH --------------------
@app.route('/register', methods=['GET','POST'])
def register():
    error = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if username and password:
            return redirect(url_for('login_page'))
        else:
            error = "Username and password required"
    return render_template('register.html', error=error)

@app.route('/login', methods=['GET','POST'])
def login_page():
    error = None
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        if username and password:
            session['logged_in'] = True
            session['username'] = username
            return redirect(url_for('index'))
        else:
            error = "Invalid credentials"
    return render_template('login.html', error=error)

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login_page'))

# -------------------- FILE UPLOAD --------------------
@app.route('/upload', methods=['POST'])
@login_required
def upload_file():
    if 'docx_file' not in request.files:
        return jsonify({'error': 'No file uploaded'}), 400
    file = request.files['docx_file']
    if file.filename == '':
        return jsonify({'error': 'No selected file'}), 400
    if allowed_file(file.filename):
        filename = secure_filename(file.filename)
        docx_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(docx_path)
        task_id = str(uuid.uuid4())
        progress_dict[task_id] = {'progress': 0}
        threading.Thread(target=process_file_background, args=(task_id, docx_path, filename)).start()
        return jsonify({'task_id': task_id}), 202
    return jsonify({'error': 'Invalid file type'}), 400

@app.route('/status/<task_id>')
@login_required
def status(task_id):
    status = progress_dict.get(task_id)
    if not status:
        return jsonify({'error': 'Invalid task'}), 404
    resp = {
        'progress': status.get('progress',0),
        'has_images': status.get('has_images', False)
    }
    if status.get('progress') == -1:
        resp['error'] = status.get('error','Unknown error')
    return jsonify(resp)

# -------------------- EDIT ALT TEXT --------------------
@app.route('/edit_alt_text/<task_id>', methods=['GET'])
@login_required
def edit_alt_text(task_id):
    status = progress_dict.get(task_id)
    if not status or 'html_content' not in status:
        return "Invalid or incomplete task", 404

    html_content = status['html_content']
    soup = BeautifulSoup(html_content, "html.parser")
    images = soup.find_all('img')

    alt_texts = { str(i): {"src": img.get("src", ""), "alt": img.get("alt", "")} for i, img in enumerate(images) }
    progress_dict[task_id]['alt_texts'] = alt_texts
    return render_template('edit_alt_text.html', alt_texts=alt_texts, task_id=task_id)

@app.route('/process_alt_text/<task_id>', methods=['POST'])
@login_required
def process_alt_text(task_id):
    status = progress_dict.get(task_id)
    if not status or 'html_content' not in status:
        return "Invalid task", 404

    html_content = status['html_content']
    soup = BeautifulSoup(html_content, "html.parser")
    alt_texts = status.get('alt_texts', {})

    for i, img in enumerate(soup.find_all('img')):
        key = f"alt_{i}"
        if key in request.form:
            img['alt'] = request.form[key]

    html_filename = f"{uuid.uuid4().hex}.html"
    html_path = os.path.join(OUTPUT_FOLDER, html_filename)
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(str(soup))

    pdf_filename = html_filename.rsplit('.',1)[0]+'.pdf'
    pdf_path = os.path.join(PDF_FOLDER, pdf_filename)
    success, error_msg = convert_html_to_pdf(html_path, pdf_path)
    if not success:
        return f"Error generating PDF: {error_msg}", 500

    # Prepare summary
    images_summary = [{"src": img.get("src",""), "alt": img.get("alt","")} for img in soup.find_all("img")]
    links_summary = [{"href": a['href'], "text": a.get_text(strip=True)} for a in soup.find_all("a", href=True)]
    summary = {
        "language": detect_language(soup.get_text(separator=" ", strip=True)),
        "metadata": {
            "title": f"Accessible PDF for {html_filename}",
            "author": "Swetha Mangai",
            "subject": "AI Empowered Accessible PDF",
            "keywords": "Accessibility, AI, PDF, Python, PrinceXML"
        },
        "images": images_summary,
        "links": links_summary,
        "html_filename": html_filename,
        "pdf_filename": pdf_filename
    }
    progress_dict[task_id]['summary'] = summary

    return redirect(url_for('accessibility_summary', task_id=task_id))

# -------------------- SUMMARY --------------------
@app.route('/summary/<task_id>')
@login_required
def accessibility_summary(task_id):
    status = progress_dict.get(task_id)
    if not status or 'summary' not in status:
        return "No summary available", 404
    summary = status['summary']
    return render_template('accessibility_summary.html', summary=summary)

# -------------------- DOWNLOAD --------------------
@app.route('/output/<filename>')
@login_required
def download_html(filename):
    path = os.path.join(OUTPUT_FOLDER, filename)
    if os.path.exists(path):
        return send_file(path, as_attachment=False)
    return "HTML not found", 404

@app.route('/pdf/<filename>')
@login_required
def download_pdf(filename):
    path = os.path.join(PDF_FOLDER, filename)
    if os.path.exists(path):
        return send_file(path, as_attachment=True)
    return "PDF not found", 404

# -------------------- MAIN --------------------
if __name__ == '__main__':
    app.run(debug=True)
