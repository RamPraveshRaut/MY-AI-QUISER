import streamlit as st
import google.generativeai as genai

st.set_page_config(page_title="Comprehensive Note Quizzer", page_icon="📝", layout="centered")
st.title("📝 Note-Analyzing AI Quizzer")

# Sidebar for API Key & Notes
st.sidebar.header("Settings")
api_key = st.sidebar.text_input("Enter Gemini API Key:", type="password")

if api_key:
    genai.configure(api_key=api_key)
    # Using Gemini 1.5 Flash for speed and long notes context
    model = genai.GenerativeModel('gemini-1.5-flash')

    # Session State Setup
    if "questions" not in st.session_state:
        st.session_state.questions = []
    if "current_index" not in st.session_state:
        st.session_state.current_index = 0
    if "notes_content" not in st.session_state:
        st.session_state.notes_content = ""

    st.sidebar.header("Your Study Material")
    notes_input = st.sidebar.text_area("Paste your full notes here:", height=250)

    if st.sidebar.button("Analyze Notes & Create ALL Questions"):
        if notes_input.strip():
            st.session_state.notes_content = notes_input
            with st.spinner("Analyzing notes line-by-line... Generating every possible question."):
                prompt = f"""
                Analyze the provided notes thoroughly. Generate an EXHAUSTIVE list of study questions covering EVERY SINGLE detail, definition, concept, formula, and factual point in these notes. 
                
                DO NOT skip anything. Generate as many questions as necessary to cover 100% of the material.

                Format the output ONLY as a numbered list where each question starts on a new line with its number (e.g., 1. What is...).

                Notes:
                {st.session_state.notes_content}
                """
                response = model.generate_content(prompt)
                
                # Extract numbered questions
                lines = response.text.strip().split("\n")
                raw_questions = [line.strip() for line in lines if line.strip() and line[0].isdigit()]
                
                if raw_questions:
                    st.session_state.questions = raw_questions
                    st.session_state.current_index = 0
                    st.sidebar.success(f"Generated {len(raw_questions)} total questions!")
                else:
                    st.sidebar.error("Could not parse questions. Try clicking again.")
        else:
            st.sidebar.warning("Please paste your notes first.")

    # Main Quiz Interface
    if st.session_state.questions:
        total = len(st.session_state.questions)
        idx = st.session_state.current_index

        if idx < total:
            st.progress((idx) / total)
            st.subheader(f"Question {idx + 1} of {total}")
            current_q = st.session_state.questions[idx]
            st.info(f"**{current_q}**")

            user_answer = st.text_area("Your Answer:", key=f"ans_{idx}")

            col1, col2 = st.columns([1, 1])
            
            if col1.button("Check Answer"):
                if user_answer.strip():
                    with st.spinner("Evaluating your answer against notes..."):
                        eval_prompt = f"""
                        Notes Context:
                        {st.session_state.notes_content}

                        Question: {current_q}
                        Student Answer: {user_answer}

                        Evaluate the answer based ONLY on the notes. 
                        1. State clearly if it is Correct, Partially Correct, or Incorrect.
                        2. Provide concise constructive feedback.
                        3. State the complete ideal answer based on the notes.
                        """
                        feedback = model.generate_content(eval_prompt)
                        st.markdown("### Feedback:")
                        st.write(feedback.text)
                else:
                    st.warning("Please type an answer first.")

            if col2.button("Next Question ▶️"):
                st.session_state.current_index += 1
                st.rerun()
        else:
            st.success("🎉 You have completed ALL questions generated from your notes!")
            if st.button("Restart Quiz"):
                st.session_state.current_index = 0
                st.rerun()
    else:
        st.write("👈 Open the sidebar menu, paste your notes, and click **Analyze Notes & Create ALL Questions** to begin!")
else:
    st.warning("Please enter your Gemini API key in the sidebar menu to get started.")
              
