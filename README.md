# ☕ Coffee Chat App

Create randomized coffee chat groups, export CSV, and generate calendar invites (.ics). Runs locally on your desktop and can be shared with a broader group.

## Features
- Upload participants via CSV (`Name`, `Email`) or add manually
- Choose group size, set date/time, duration, title, and location/video link
- Avoids repeating recent pairings (configurable window)
- Export results as CSV
- Download a ZIP of calendar invites (.ics), one event per group
- Saves pairing history in `coffee_chat_history.csv`

## Quick start (local desktop)
1. Install Python 3.9+.
2. Open a terminal in this folder.
3. Install dependencies:
   ```
   pip install -r requirements.txt
   ```
4. Run the app:
   ```
   streamlit run coffee_chat.py
   ```
5. Your browser will open at a local URL (e.g., `http://localhost:8501`).

## CSV format
Provide a `.csv` with at least:
```
Name,Email
Alice,alice@example.com
Bob,bob@example.com
```
Column names are case-insensitive; alternative names like `Full Name` or `E-mail` are detected.

## Sharing with your broader group
- Share the folder (this file, `coffee_chat.py`, and `requirements.txt`). Others can run the same steps above.
- Deploy to Streamlit Community Cloud:
  - Put this folder in a Git repo (GitHub/GitLab).
  - Create an app on Streamlit Community Cloud, select your repo, and set `coffee_chat.py` as the entry file.
  - Share the public app URL with your group.

## Notes
- Calendar invites are generated in UTC based on your provided UTC offset.
- Pairing history is appended to `coffee_chat_history.csv` to help avoid recent repeats.


