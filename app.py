import io
import json
import re
import traceback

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

st.set_page_config(page_title="AI Chat & Quizzer", page_icon="🧠", layout="wide")
st.title("💬 Note-Analyzing AI Chat & Quizzer")

# Sidebar: settings, mode, uploads
with st.sidebar:
    st.header("Settings & Uploads")
    # Support reading key from Streamlit secrets if present
    default_key = ""
    try:
        default_key = st.secrets.get("GEMINI_API_KEY", "")
    except Exception:
        default_key = ""

    api_key = st.text_input("Enter Gemini API Key", type="password", value=default_key)
    mode = st.radio("Mode", ("Chat", "Quiz"))

    uploaded_files = st.file_uploader(
        "Upload study materials (PDF, TXT, Images)",
        type=["pdf", "txt", "png", "jpg", "jpeg"],
        accept_multiple_files=True,
    )

    st.markdown("---")
    st.write("Tooling status:")
    st.write(f"PyMuPDF (PDF): {'available' if fitz else 'missing'}")
    st.write(f"Pillow (Images): {'available' if Image else 'missing'}")
    st.write(f"pytesseract (OCR): {'available' if pytesseract else 'missing'}")

if not api_key:
    st.warning("Please enter your Gemini API key in the sidebar to start.")
    st.stop()

# Configure Gemini model
genai.configure(api_key=api_key)
# You can change the model string if you don't have access to gemini-1.5-flash
MODEL_NAME = "gemini-1.5-flash"
model = genai.GenerativeModel(MODEL_NAME)

# Helper: safe wrapper for model generation with diagnostics
def safe_generate(prompt: str):
    """Call model.generate_content and show helpful diagnostics on failure.

    Returns the response object on success, or None on failure.
    """
    try:
        response = model.generate_content(prompt)
        return response
    except Exception as e:
        # Surface the error and full traceback in the app UI so you can debug.
        st.error("API call to Generative AI failed — see details below.")
        st.markdown("**Error:**")
        st.text(repr(e))
        st.markdown("**Traceback:**")
        st.text(traceback.format_exc())

        # Add quick guidance to resolve common causes
        st.info(
            "Common causes: invalid/expired API key, the model name is not available to your project, the Generative AI API is not enabled, or billing is not set up."
        )
        st.info(
            "Recommended checks: 1) Verify API key (use Streamlit secrets or env var). 2) In GCP Console, enable the Generative AI API and ensure billing is active. 3) Confirm your account has access to the model name used."
        )

        # Optionally try a lightweight connectivity check if possible
        try:
            # Some SDKs provide a models listing — guard this in try/except
            if hasattr(genai, "list_models"):
                try:
                    models = genai.list_models()
                    st.write("Available models (sample):", json.dumps(models[:10], default=str))
                except Exception:
                    pass
        except Exception:
            pass

        return None

# Helpers for extracting text
@st.cache_data
def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> str:
    if not fitz:
        return ""
    text = []
    try:
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
        for page in doc:
            text.append(page.get_text())
        return "\n".join(text)
    except Exception:
        return ""

@st.cache_data
def extract_text_from_image_bytes(img_bytes: bytes) -> str:
    if not Image or not pytesseract:
        return ""
    try:
        img = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        return pytesseract.image_to_string(img)
    except Exception:
        return ""

# Read uploaded files and collect extracted text
def process_uploaded_files(files):
    extracted = []
    previews = []
    if not files:
        return "", []

    for file in files:
        name = getattr(file, "name", "uploaded_file")
        b = file.read()
        # Reset stream if possible
        try:
            file.seek(0)
        except Exception:
            pass

        if name.lower().endswith(".pdf"):
            txt = extract_text_from_pdf_bytes(b)
            extracted.append(f"[PDF] {name}:\n" + (txt or "(no text extracted)"))
            previews.append((name, "pdf", txt[:1000]))
        elif name.lower().endswith(('.png', '.jpg', '.jpeg')):
            txt = extract_text_from_image_bytes(b)
            extracted.append(f"[IMAGE] {name}:\n" + (txt or "(no text extracted)"))
            previews.append((name, "image", txt[:1000]))
        elif name.lower().endswith('.txt') or file.type == 'text/plain':
            try:
                txt = b.decode('utf-8')
            except Exception:
                txt = b.decode('latin-1', errors='ignore')
            extracted.append(f"[TEXT] {name}:\n" + txt)
            previews.append((name, "text", txt[:1000]))
        else:
            # Unknown; try to decode
            try:
                txt = b.decode('utf-8')
                extracted.append(f"[FILE] {name}:\n" + txt)
                previews.append((name, "text", txt[:1000]))
            except Exception:
                previews.append((name, "binary", "(binary file - no preview)"))

    return "\n\n".join(extracted), previews

# Process files now
notes_text, file_previews = process_uploaded_files(uploaded_files)

if file_previews:
    with st.sidebar.expander("File previews / extracted text", expanded=False):
        for nm, typ, preview in file_previews:
            st.write(f"**{nm}** ({typ})")
            st.write(preview if preview else "(no preview)")

# Set up session state for chat and quiz
if "messages" not in st.session_state:
    st.session_state.messages = []
if "questions" not in st.session_state:
    st.session_state.questions = []
if "current_index" not in st.session_state:
    st.session_state.current_index = 0
if "notes_content" not in st.session_state:
    st.session_state.notes_content = notes_text

# Keep notes_content updated if new files uploaded
if notes_text.strip():
    st.session_state.notes_content = notes_text

# Utility: try to parse JSON from assistant response for chart instructions
def try_parse_json(text: str):
    # Try fenced ```json blocks first
    m = re.search(r"```json\s*(\{[\s\S]*?\})\s*```", text)
    if not m:
        # Try to find the first {...} block
        m = re.search(r"(\{[\s\S]*\})", text)
    if not m:
        return None
    candidate = m.group(1)
    try:
        return json.loads(candidate)
    except Exception:
        # attempt to fix common trailing commas
        try:
            candidate_fixed = re.sub(r",\s*}\s*", "}", candidate)
            return json.loads(candidate_fixed)
        except Exception:
            return None

# Chart renderer
def render_chart_from_json(spec: dict):
    try:
        # Lazy import so missing matplotlib doesn't crash the whole app
        try:
            import matplotlib.pyplot as plt
        except Exception:
            st.error("matplotlib is not installed — chart rendering is disabled.")
            return

        ctype = spec.get("chart_type", "bar")
        data = spec.get("data", {})
        labels = data.get("labels") or data.get("x")
        values = data.get("values") or data.get("y")
        title = spec.get("title", "Chart")

        if not labels or not values or len(labels) != len(values):
            st.error("Chart JSON found but data is invalid or mismatched.")
            return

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
    except Exception as e:
        st.error(f"Could not render chart: {e}")

# UI: different behavior for Chat vs Quiz
if mode == "Chat":
    st.subheader("Chat Mode")

    # Display chat history
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])

    if prompt := st.chat_input("Ask a question, request quiz questions, or ask the AI to generate a chart/diagram..."):
        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        # Build full prompt with file context
        full_prompt = prompt
        if st.session_state.notes_content:
            full_prompt += "\n\nContext (extracted from uploaded files):\n" + st.session_state.notes_content

        # Instruct the model how to return chart specs if requested
        system_hint = (
            "If the user requests a chart/diagram, output a JSON object describing the chart in the following format:\n"
            "{\n  \"chart_type\": \"bar|line|pie|scatter\",\n  \"title\": \"...\",\n  \"data\": { \"labels\": [...], \"values\": [...] }\n}\n"
            "Wrap JSON in a triple-backtick block with language json when possible. Otherwise plain JSON is fine."
        )

        with st.chat_message("assistant"):
            # Combine hint and user prompt
            model_prompt = system_hint + "\nUser request:\n" + full_prompt
            response = safe_generate(model_prompt)
            if response is not None:
                text = response.text
                st.markdown(text)
                st.session_state.messages.append({"role": "assistant", "content": text})

                # Try to parse JSON for chart rendering
                spec = try_parse_json(text)
                if spec:
                    st.success("Detected chart specification in assistant response — rendering below.")
                    render_chart_from_json(spec)
            else:
                st.error("Failed to get assistant response. See diagnostics above.")

elif mode == "Quiz":
    st.subheader("Quiz Mode — Generate and Evaluate Questions from your notes")

    st.write("Notes/context used for quiz generation: ")
    if st.session_state.notes_content:
        st.text_area("Extracted Notes (read-only)", value=st.session_state.notes_content, height=200)
    else:
        st.info("No notes extracted from uploaded files. Paste your notes as a .txt or upload PDFs/images to extract.")

    if st.button("Analyze Notes & Create ALL Questions"):
        if not st.session_state.notes_content.strip():
            st.warning("No notes to analyze. Please upload files or paste notes into a text file and upload.")
        else:
            with st.spinner("Generating exhaustive list of questions from notes..."):
                prompt = f"Analyze the provided notes thoroughly and generate an exhaustive numbered list of study questions covering all details.\n\nNotes:\n{st.session_state.notes_content}"
                response = safe_generate(prompt)
                if response is not None:
                    lines = response.text.strip().splitlines()
                    raw_questions = [line.strip() for line in lines if line.strip() and re.match(r"^\d+\.", line.strip())]
                    if raw_questions:
                        st.session_state.questions = raw_questions
                        st.session_state.current_index = 0
                        st.success(f"Generated {len(raw_questions)} questions.")
                    else:
                        st.error("Could not parse questions from model output. Try again or reduce note size.")
                else:
                    st.error("Failed to generate questions. See diagnostics above.")

    # Show quiz if available
    if st.session_state.questions:
        total = len(st.session_state.questions)
        idx = st.session_state.current_index

        if idx < total:
            st.progress(idx / total)
            st.subheader(f"Question {idx+1} of {total}")
            current_q = st.session_state.questions[idx]
            st.info(f"**{current_q}**")

            user_answer = st.text_area("Your Answer:", key=f"ans_{idx}")

            col1, col2 = st.columns(2)
            if col1.button("Check Answer"):
                if user_answer.strip():
                    with st.spinner("Evaluating your answer..."):
                        eval_prompt = (
                            f"Notes Context:\n{st.session_state.notes_content}\n\nQuestion: {current_q}\nStudent Answer: {user_answer}\n\n"
                            "Evaluate the student answer based ONLY on the notes.\n"
                            "1) State if the answer is Correct, Partially Correct, or Incorrect.\n"
                            "2) Provide concise constructive feedback.\n"
                            "3) Provide the complete ideal answer based on the notes."
                        )
                        feedback = safe_generate(eval_prompt)
                        if feedback is not None:
                            st.markdown("### Feedback:")
                            st.write(feedback.text)
                        else:
                            st.error("Failed to evaluate answer. See diagnostics above.")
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
st.markdown("---")
st.write("Tips: For best results with charts, ask the assistant to return a JSON chart spec as described in the sidebar hint.\n"
         "If PDF/image extraction is required, ensure the dependencies are installed: PyMuPDF, Pillow, pytesseract.\n"
         "Install with: pip install streamlit google-generativeai pymupdf pillow pytesseract matplotlib")
