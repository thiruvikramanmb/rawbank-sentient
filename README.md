# Sentient: fraud intelligence for Rawbank

One app with two parts:

- **Command Centre:** shows which transactions look risky and which case to open first.
- **Investigation Copilot:** answers questions about a case and shows the evidence.

All data is synthetic. This is an academic prototype. It is not a Rawbank system.

## Run it on Windows

**You need (install once):**

1. [Python 3.13](https://www.python.org/downloads/). Versions 3.11 to 3.14 also work. In 3.15 the app works, but search by meaning does not yet. Tick **Add python.exe to PATH** in the installer.
2. [Node.js](https://nodejs.org) LTS.
3. [VS Code](https://code.visualstudio.com).

**Steps:**

1. Right-click the zip and choose **Extract All**. Use a short folder, such as `C:\Projects`. Do not run it from inside the zip.
2. In VS Code choose **File > Open Folder** and pick `rawbank-sentient` (the folder that contains `setup.bat`).
3. Choose **Terminal > New Terminal**.
4. Type this and press Enter. Do it one time only. It takes a few minutes.

   ```
   .\setup.bat
   ```

5. Type this each time you want to use the app:

   ```
   .\start.bat
   ```

Your browser opens **http://localhost:3000**. Two black windows also open. Keep them open. Close them to stop the app.

## Turn on the AI (free)

The app works without this. With a key, the AI writes the Copilot answers.

1. Make your own key at https://console.groq.com/keys
2. Open the file `.env` in VS Code (setup made it for you).
3. Replace `paste_your_key_here` with your key and save.
4. Close the two black windows and run `.\start.bat` again.

The bottom left of the app now says that AI writing is on. Never share `.env` and never put it on GitHub.

## Turn on search by meaning

This uses the `multilingual-e5-small` model and FAISS from the required stack. It is a big download.

```
.\setup-ai.bat
```

Then restart the app. The first start downloads the model (about 500 MB). The app works while it loads.

## Useful commands

Run these from the main folder.

| What | Command |
|---|---|
| Make the dataset again | `.venv\Scripts\python.exe data_generator\generate_dataset.py` |
| Check the dataset (32 checks) | `.venv\Scripts\python.exe data_generator\validate_dataset.py` |
| Compare with the answer key | `.venv\Scripts\python.exe evaluation\evaluate.py` |
| Run the 37 tests | `cd backend` then `..\.venv\Scripts\python.exe -m pytest -q` |
| See the API | http://127.0.0.1:8000/docs while the app runs |

After you change website code, run `npm run build` in the `frontend` folder. After you change Python code or data, restart the app.

## If something goes wrong

| You see | Do this |
|---|---|
| Python or Node.js was not found | Install it, close VS Code fully, open it again |
| Port 8000 or 3000 is already in use | Close old Sentient windows, or restart the computer |
| The page says it cannot reach the backend | Look at the "Sentient backend" window. Wait 10 seconds and refresh |
| `npm ci` fails | Check the internet connection and run `.\setup.bat` again |
| The AI does not write | Look at the note under the answer. It tells you the reason |

## Folders

```
data/             the dataset (2,500 rows, 110 columns) and the supplied schema
data_generator/   makes the dataset and checks it
evaluation/       the answer key. The app never reads it
backend/app/      FastAPI: rules, analytics, evidence, search, Copilot
backend/tests/    37 tests
frontend/src/     Next.js website
docs/             HOW_IT_WORKS.md: read this before you present
```
