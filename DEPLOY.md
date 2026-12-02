FREE HOST - STEP BY STEP
Option 1: RENDER (Recommended, free, easiest)
1. Push this folder to GitHub (create repo, upload files)
2. Go to render.com > New > Web Service > Connect GitHub repo
3. Build: pip install -r requirements.txt | Start: python bot.py
4. Env Vars: DISCORD_TOKEN=your_token | DEV_IDS=490841388255019032
5. Deploy -> bot goes ONLINE
6. Keep it awake: Go to uptimerobot.com (free) > Add Monitor > HTTP > URL = your Render URL (https://rosearch-bot.onrender.com) > Every 5 min. Render free sleeps after 15min, UptimeRobot pings it awake.

Option 2: REPLIT (Easiest, no GitHub)
1. replit.com > Create Repl > Import from GitHub / Upload files
2. Secrets (lock icon): DISCORD_TOKEN=your_token
3. Run: python bot.py -> Always On is paid, free sleeps but Replit has free always-on via UptimeRobot too.

Option 3: FLY.IO (Truly free 24/7, no sleep)
1. Install flyctl, fly launch, fly secrets set DISCORD_TOKEN=xxx, fly deploy
2. Free: 3 shared VMs, no sleep.

Option 4: ORACLE CLOUD (Best free, advanced)
Always Free: 2 VMs forever, no sleep. Use if you know Linux.

Pick Render for now.
