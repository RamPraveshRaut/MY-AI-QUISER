import io
import os
import re
import json
import hashlib
import logging
import csv
from typing import Optional, Dict, Any, List

import streamlit as st
import google.generativeai as genai

# Optional tools: PDF and OCR
try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None

try:
    from PIL import Image
    import pytesseract
except Exception:
    Image = None
    pytesseract = None

import matplotlib.pyplot as plt

# ---------- App identity and simple styling ----------
APP_NAME = "Bikesh — AI Note Chat & Quizzer"
st.set_page_config(page_title=APP_NAME, page_icon="🧠", layout="wide")

st.markdown(
    f"""
    <div style='display:flex;align-items:center;gap:12px'>
      <h1 style='margin:0'>{APP_NAME}</h1>
      <div style='color:gray'>
        <small>Clean, focused note analysis, chat and quiz experience</small>
      </div>
    </div>
    """,
    unsafe_allow_html=True,
)

# Simple logger
logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

# ---------- Sidebar: settings and uploads (clean) ----------
with st.sidebar:
    st.header("Settings & Uploads")

    # Prefer environment or Streamlit secrets for the Gemini API key
    DEFAULT_API_KEY = os.environ.get("GEMINI_API_KEY") or st.secrets.get("GEMINI_API_KEY", None)
    api_key_override = st.text_input("Gemini API Key (optional override)", type="password")
    api_key = api_key_override.strip() or DEFAULT_API_KEY

    st.divider()
    mode = st.radio("Mode", ("Chat", "Quiz"))

    uploaded_files = st.file_uploader(
        "Upload study materials (PDF, TXT, Images)",
        type=["pdf", "txt", "png", "jpg", "jpeg"],
        accept_multiple_files=True,
    )

    st.divider()
    st.caption("Optional tooling — install to enable PDF/image extraction")
    st.write(f"PyMuPDF (PDF): {'available' if fitz else 'missing'}")
    st.write(f"Pillow (Images): {'available' if Image else 'missing'}")
    st.write(f"pytesseract (OCR): {'available' if pytesseract else 'missing'}")

if not api_key:
    st.warning("Please set GEMINI_API_KEY in environment or Streamlit secrets, or paste it into the sidebar to continue.")
    st.stop()

# Configure Gemini model
genai.configure(api_key=api_key)
model = genai.GenerativeModel("gemini-1.5-flash")

# ---------- Helpers ----------
@st.cache_data
def hash_bytes(b: bytes) -> str:
    return hashlib.sha1(b).hexdigest()

@st.cache_data
def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> str:
    if not fitz:
        return ""
    text = []
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        # limit expensive extraction for preview to avoid long waits
        for page in doc:
            text.append(page.get_text())
        return "\n".join(text)
    except Exception:
        logger.exception("PDF extraction failed")
        return ""

@st.cache_data
def extract_text_from_image_bytes(img_bytes: bytes) -> str:
    if not Image or not pytesseract:
        return ""
    try:
        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        return pytesseract.image_to_string(img)
    except Exception:
        logger.exception("Image OCR failed")
        return ""


def try_parse_json(text: str) -> Optional[Dict[str, Any]]:
    """Attempt to find and parse a JSON object inside text.

    Falls back to some fixes (trailing commas, python dict literal using ast) when necessary.
    """
    import ast

    # look for ```json { ... } ``` blocks first
    m = re.search(r"```json\s*(\{[\s\S]*?\})\s*```", text)
    if not m:
        m = re.search(r"(\{[\s\S]*\})", text)
    if not m:
        return None
    candidate = m.group(1)
    try:
        return json.loads(candidate)
    except Exception:
        # try to clean trailing commas
        try:
            candidate_fixed = re.sub(r",\s*}\s*", "}", candidate)
            candidate_fixed = re.sub(r",\s*\]\s*", "]", candidate_fixed)
            return json.loads(candidate_fixed)
        except Exception:
            try:
                # ast literal_eval can parse Python-style dicts (single quotes, unquoted keys)
                return ast.literal_eval(candidate)
            except Exception:
                logger.exception("Failed to parse JSON from model output")
                return None


def normalize_values(values: List[Any]) -> List[float]:
    normalized: List[float] = []
    for v in values:
        if v is None:
            normalized.append(0.0)
            continue
        if isinstance(v, (int, float)):
            normalized.append(float(v))
            continue
        if isinstance(v, str):
            s = v.strip().replace(",", "")
            try:
                if s == "":
                    normalized.append(0.0)
                else:
                    normalized.append(float(s))
                continue
            except Exception:
                # not numeric
                normalized.append(0.0)
                continue
        try:
            normalized.append(float(v))
        except Exception:
            normalized.append(0.0)
    return normalized


# Process uploaded files
def process_uploaded_files(files):
    extracted = []
    previews = []
    if not files:
        return "", []

    for file in files:
        name = getattr(file, "name", "uploaded_file")
        b = file.read()
        try:
            file.seek(0)
        except Exception:
            pass

        if name.lower().endswith(".pdf"):
            txt = extract_text_from_pdf_bytes(b)
            extracted.append(f"[PDF] {name}:\n" + (txt or "(no text extracted)"))
            previews.append((name, "pdf", (txt or "")[:1000]))
        elif name.lower().endswith(('.png', '.jpg', '.jpeg')):
            txt = extract_text_from_image_bytes(b)
            extracted.append(f"[IMAGE] {name}:\n" + (txt or "(no text extracted)"))
            previews.append((name, "image", (txt or "")[:1000]))
        elif name.lower().endswith('.txt') or getattr(file, 'type', '') == 'text/plain':
            try:
                txt = b.decode('utf-8')
            except Exception:
                txt = b.decode('latin-1', errors='ignore')
            extracted.append(f"[TEXT] {name}:\n" + txt)
            previews.append((name, "text", txt[:1000]))
        else:
            try:
                txt = b.decode('utf-8')
                extracted.append(f"[FILE] {name}:\n" + txt)
                previews.append((name, "text", txt[:1000]))
            except Exception:
                previews.append((name, "binary", "(binary file - no preview)"))

    return "\n\n".join(extracted), previews


# Extract notes once and store in session
notes_text, file_previews = process_uploaded_files(uploaded_files)

if file_previews:
    with st.sidebar.expander("File previews / extracted text", expanded=False):
        for nm, typ, preview in file_previews:
            st.write(f"**{nm}** ({typ})")
            st.write(preview if preview else "(no preview)")

# Initialize session state
if "messages" not in st.session_state:
    st.session_state.messages = []
if "questions" not in st.session_state:
    st.session_state.questions = []
if "current_index" not in st.session_state:
    st.session_state.current_index = 0
if "notes_content" not in st.session_state:
    st.session_state.notes_content = notes_text

if notes_text.strip():
    st.session_state.notes_content = notes_text

# Simple summarization helper using the model (keeps prompts short)
@st.cache_data
def summarize_notes(notes: str) -> str:
    if not notes:
        return ""
    # chunk by characters to avoid huge prompts
    CHUNK = 2000
    chunks = [notes[i:i+CHUNK] for i in range(0, len(notes), CHUNK)]
    summaries = []
    for c in chunks:
        prompt = (
            "Summarize the following study notes into 2-3 concise sentences, capturing the key concepts and terminology:\n\n"
            + c
        )
        try:
            r = model.generate_content(prompt)
            summaries.append(r.text.strip())
        except Exception:
            logger.exception("Summarization call failed")
    if not summaries:
        return ""
    # synthesize a final short summary
    synth_prompt = "Combine these summaries into a single concise summary (2-4 sentences):\n\n" + "\n\n".join(summaries)
    try:
        final = model.generate_content(synth_prompt)
        return final.text.strip()
    except Exception:
        logger.exception("Synthesis summarization failed")
        return "\n\n".join(summaries)

# Use summary in prompts to reduce token usage
notes_summary = summarize_notes(st.session_state.notes_content)

# Chart renderer
def render_chart_from_json(spec: Dict[str, Any]):
    try:
        ctype = spec.get("chart_type", "bar")
        data = spec.get("data", {})
        labels = data.get("labels") or data.get("x")
        values = data.get("values") or data.get("y")
        title = spec.get("title", "Chart")

        if not labels or not values or len(labels) != len(values):
            st.error("Chart JSON found but data is invalid or mismatched.")
            return

        values = normalize_values(values)

        fig, ax = plt.subplots()
        if ctype == "bar":
            ax.bar(labels, values)
        elif ctype == "line":
            ax.plot(labels, values, marker='o')
        elif ctype == "pie":
            ax.pie(values, labels=labels, autopct='%1.1f%%')
        elif ctype == "scatter":
            ax.scatter(labels, values)
        else:
            ax.bar(labels, values)

        ax.set_title(title)
        plt.xticks(rotation=45)
        st.pyplot(fig)
    except Exception:
        logger.exception("Chart rendering failed")
        st.error("Could not render chart from the assistant's output.")


# ---------- Export helpers for questions ----------
def export_questions_json(items: List[Dict[str, Any]]) -> str:
    return json.dumps({"items": items}, indent=2, ensure_ascii=False)


def export_questions_csv(items: List[Dict[str, Any]]) -> str:
    # Create CSV with columns: id, question, ideal_answer, type, difficulty, options(json)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "question", "ideal_answer", "type", "difficulty", "options"])
    for it in items:
        opts = it.get("options")
        opts_json = json.dumps(opts, ensure_ascii=False) if opts is not None else ""
        writer.writerow([
            it.get("id", ""),
            it.get("question", ""),
            it.get("ideal_answer", ""),
            it.get("type", ""),
            it.get("difficulty", ""),
            opts_json,
        ])
    return output.getvalue()


def export_questions_anki_csv(items: List[Dict[str, Any]]) -> str:
    # Anki CSV uses front,back columns. We'll put question as front and ideal_answer+explanation as back.
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Front", "Back"])
    for it in items:
        front = it.get("question", "")
        back = it.get("ideal_answer", "")
        explanation = it.get("explanation")
        if explanation:
            back = back + "\n\nExplanation:\n" + str(explanation)
        writer.writerow([front, back])
    return output.getvalue()


# ---------- UI modes: Chat & Quiz (clean layout) ----------
if mode == "Chat":
    st.subheader("Chat Mode — Ask Bikesh anything about your notes")

    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    prompt = st.chat_input("Ask a question, request quiz questions, or ask the AI to generate a chart...")
    if prompt:
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        full_prompt = prompt
        if notes_summary:
            full_prompt += "\n\nContext (summary of uploaded notes):\n" + notes_summary
        elif st.session_state.notes_content:
            # fallback to raw notes if summary not available
            full_prompt += "\n\nContext (extracted notes):\n" + st.session_state.notes_content[:3000]

        system_hint = (
            "If the user requests a chart/diagram, output a JSON object describing the chart in the following format:\n"
            "{\n  \"chart_type\": \"bar|line|pie|scatter\",\n  \"title\": \"...\",\n  \"data\": { \"labels\": [...], \"values\": [...] }\n}\n"
            "Wrap JSON in a triple-backtick block with language json when possible."
        )

        with st.chat_message("assistant"):
            model_prompt = system_hint + "\nUser request:\n" + full_prompt
            try:
                response = model.generate_content(model_prompt)
                text = response.text
            except Exception:
                logger.exception("Model generate failed")
                text = "Sorry, I couldn't reach the model right now."

            st.markdown(text)
            st.session_state.messages.append({"role": "assistant", "content": text})

            spec = try_parse_json(text)
            if spec:
                st.success("Detected chart specification in assistant response — rendering below.")
                render_chart_from_json(spec)

elif mode == "Quiz":
    st.subheader("Quiz Mode — Generate and Evaluate Questions from your notes")

    st.write("Notes/context used for quiz generation:")
    if st.session_state.notes_content:
        st.text_area("Extracted Notes (read-only)", value=st.session_state.notes_content, height=200)
    else:
        st.info("No notes extracted from uploaded files. Upload or paste notes to generate quizzes.")

    with st.expander("Prompt templates & examples", expanded=False):
        st.markdown(
            """
            **Structured generation (recommended)**

            Prompt example:

            ```text
            Analyze the notes and return JSON in this exact format:
            {"items": [ {"id":1, "type":"mcq", "difficulty":"medium", "question":"...", "options":["A","B","C","D"], "ideal_answer":"B", "explanation":"..."} ] }
            Only use content from the notes. If answer is not in notes, don't invent it.
            ```

            **Evaluation example**

            ```text
            Notes: <summary or relevant chunks>
            Question: <question text>
            Student answer: <student text>

            Return JSON: {"verdict":"Correct|Partially Correct|Incorrect","score":0-100,"feedback":"...","ideal_answer":"..."}
            ```
            """
        )

    if st.button("Analyze Notes & Create ALL Questions"):
        if not st.session_state.notes_content.strip():
            st.warning("No notes to analyze. Please upload files or paste notes.")
        else:
            with st.spinner("Generating questions from notes..."):
                prompt = (
                    "Analyze the provided notes thoroughly and generate a numbered JSON list of study questions in this exact format:\n"
                    "{ \"items\": [ { \"id\":1, \"question\":\"...\", \"ideal_answer\":\"...\" }, ... ] }\n\nNotes:\n"
                    + st.session_state.notes_content
                )
                try:
                    response = model.generate_content(prompt)
                    parsed = try_parse_json(response.text)
                    if parsed and isinstance(parsed.get("items"), list):
                        st.session_state.questions = parsed["items"]
                        st.session_state.current_index = 0
                        st.success(f"Generated {len(parsed['items'])} questions.")
                    else:
                        st.error("Could not parse questions from model output. Try again or reduce note size.")
                except Exception:
                    logger.exception("Question generation failed")
                    st.error("Question generation failed. See logs.")

    if st.session_state.questions:
        total = len(st.session_state.questions)
        idx = st.session_state.current_index

        # Export area (download buttons)
        with st.expander("Export / Download Questions", expanded=False):
            items = st.session_state.questions
            json_str = export_questions_json(items)
            csv_str = export_questions_csv(items)
            anki_str = export_questions_anki_csv(items)

            st.download_button("Download JSON", data=json_str, file_name="questions.json", mime="application/json")
            st.download_button("Download CSV", data=csv_str, file_name="questions.csv", mime="text/csv")
            st.download_button("Download Anki CSV (Front,Back)", data=anki_str, file_name="questions_anki.csv", mime="text/csv")

        if idx < total:
            st.progress(idx / total)
            st.subheader(f"Question {idx+1} of {total}")
            current = st.session_state.questions[idx]
            qtext = current.get("question") if isinstance(current, dict) else str(current)
            st.info(f"**{qtext}**")

            user_answer = st.text_area("Your Answer:", key=f"ans_{idx}")

            col1, col2 = st.columns(2)
            if col1.button("Check Answer"):
                if user_answer.strip():
                    with st.spinner("Evaluating your answer..."):
                        eval_prompt = (
                            f"Notes Context:\n{notes_summary or st.session_state.notes_content}\n\nQuestion: {qtext}\nStudent Answer: {user_answer}\n\n"
                            "Evaluate the student answer based ONLY on the notes.\n"
                            "1) State if the answer is Correct, Partially Correct, or Incorrect.\n"
                            "2) Provide concise constructive feedback.\n"
                            "3) Provide the complete ideal answer based on the notes."
                        )
                        try:
                            feedback = model.generate_content(eval_prompt)
                            st.markdown("### Feedback:")
                            st.write(feedback.text)
                        except Exception:
                            logger.exception("Evaluation failed")
                            st.error("Evaluation failed. See logs.")
                else:
                    st.warning("Please type an answer first.")

            if col2.button("Next Question ▶️"):
                st.session_state.current_index += 1
                st.experimental_rerun()
        else:
            st.success("🎉 You have completed ALL questions generated from your notes!")
            if st.button("Restart Quiz"):
                st.session_state.current_index = 0
                st.experimental_rerun()

# Footer tips
st.divider()
st.markdown(
    "For best results, set GEMINI_API_KEY in Streamlit secrets or environment variables.\n"
    "If PDF/image extraction is required, ensure PyMuPDF, Pillow and pytesseract are installed.\n"
    "Install with: pip install streamlit google-generativeai pymupdf pillow pytesseract matplotlib",
)
