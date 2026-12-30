# Getting started
1. pull the UserStudy repo
2. create python environment in project folder: 
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
3. install libraries: pip install streamlit supabase 
4. get necesssary csv and md files from Magdalena Schwarzkopf
5. setting up .streamlit/secrets.toml with url and key (ask Magdalena Schwarzkopf)

# UserStudy
A Streamlit application for a user study

app.py is the app created with streamlit, the thing participants use
assignment.py is to assign randomly
database.py is to save the responses
requirements.py are the required python packages

how to start the app: (run the following in power shell)
set TEST_MODE = true , if you want to see the whole study
streamlit run app.py

pilot:
each comment with "pilot" is an instruction on what to change after the pilot study


the link that participants will click on on prolific to get to my study:
https://userstudy-gbxezjew4zusm9g5upjwlr.streamlit.app/

data is stored:
on Magdalena Schwarzkopfs supabase account