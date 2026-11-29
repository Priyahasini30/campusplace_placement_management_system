# Placement Management System — Deployment Guide for Render.com

This guide provides the exact steps to deploy your **Placement Management System** to [Render.com](https://render.com) with a free public `https://...` URL.

---

## 1. Pre-configured Production Files
All required production files are already configured and committed to your local Git repository:
- `Procfile` (`web: gunicorn app:app`)
- `render.yaml` (Render Blueprint definition)
- `requirements.txt` (includes `Flask`, `Werkzeug`, `gunicorn`)
- `.gitignore` (excludes temporary caches)
- Dynamic `$PORT` binding in `app.py`

---

## 2. Step-by-Step Deployment Instructions

### Step A: Push to Your GitHub Account
1. Go to [github.com/new](https://github.com/new) and log in.
2. Enter a repository name, for example: `placement-management-system`.
3. Keep it **Public** (or Private) and leave **"Add a README"**, **".gitignore"**, and **"License"** UNCHECKED (since your repository is already initialized).
4. Click **Create repository**.
5. Copy your GitHub repository URL (e.g., `https://github.com/<your-username>/placement-management-system.git`).
6. Run these two commands in PowerShell:

```powershell
cd "c:\Users\penug\OneDrive\Desktop\placement management system\placement_management_system"
git remote add origin https://github.com/<your-username>/placement-management-system.git
git push -u origin main
```

*(If prompted, complete the quick browser login for GitHub).*

---

### Step B: Deploy on Render.com (100% Free)
1. Go to [dashboard.render.com](https://dashboard.render.com/) and sign in with GitHub (recommended).
2. Click the **"New +"** button in the top right and select **"Web Service"**.
3. Choose **"Build and deploy from a Git repository"** and select your `placement-management-system` repository.
4. Render will auto-detect the configuration, or you can verify these settings:
   - **Name:** `placement-management-system` (or any name you choose)
   - **Region:** Any (e.g., Singapore or Frankfurt)
   - **Branch:** `main`
   - **Runtime:** `Python 3`
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `gunicorn app:app`
   - **Instance Type:** `Free`
5. Click **"Deploy Web Service"**.

---

## 3. That's It!
Render will install your dependencies, run `init_db()` to automatically create and seed all 9 SQLite tables and demo accounts, and output your live URL:

🌐 **`https://placement-management-system-xxxx.onrender.com`**

You can immediately share this link with professors, recruiters, or peers to test all 4 role portals!
