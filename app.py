import streamlit as st
import google.generativeai as genai

st.set_page_config(page_title="AI Chat & Quizzer", layout="wide")
st.title("💬 Note-Analyzing AI Chat")

# Sidebar for API Key & File Uploads
with st.sidebar:
    st.header("Settings & Uploads")
    api_key = st.text_input("Enter Gemini API Key", type="password")
    
    # File uploader for images, PDFs, and text
    uploaded_files = st.file_uploader(
        "Upload study materials (PDF, TXT, Images)", 
        type=["pdf", "txt", "png", "jpg", "jpeg"], 
        accept_multiple_files=True
    )

if not api_key:
    st.warning("Please enter your Gemini API key in the sidebar to start.")
    st.stop()

# Configure Gemini
genai.configure(api_key=api_key)
model = genai.GenerativeModel("gemini-1.5-flash")

# Initialize chat history
if "messages" not in st.session_state:
    st.session_state.messages = []

# Display previous chat messages
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

# Chat input at the bottom
if prompt := st.chat_input("Ask a question or request quiz questions..."):
    # Append user message
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # Process files if attached
    file_contents = []
    if uploaded_files:
        for file in uploaded_files:
            if file.type == "text/plain":
                file_contents.append(file.read().decode("utf-8"))

    # Construct prompt with file context
    full_prompt = prompt
    if file_contents:
        full_prompt += "\n\nContext from files:\n" + "\n".join(file_contents)

    # Generate response from Gemini
    with st.chat_message("assistant"):
        response = model.generate_content(full_prompt)
        st.markdown(response.text)
        st.session_state.messages.append({"role": "assistant", "content": response.text})
