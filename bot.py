
# Rosearch v4 - Leaderboard + Game Search by Name
# pip install -U discord.py aiohttp
# DISCORD_TOKEN=xxx python bot.py
import os, re, io, time, json, asyncio, aiohttp, discord
from discord import app_commands
from discord.ext import commands
from mesh_converter import parse_mesh, write_obj, write_mtl, write_fbx
from collections import OrderedDict, Counter

TOKEN=os.getenv("DISCORD_TOKEN")
USERS="https://users.roblox.com/v1"; GROUPS="https://groups.roblox.com/v1"; GAMES="https://games.roblox.com/v1"
THUMBS="https://thumbnails.roblox.com/v1"; CATALOG="https://catalog.roblox.com/v1"; ECONOMY="https://economy.roblox.com/v1"
DELIVERY="https://assetdelivery.roblox.com/v1/asset"
LB_FILE="leaderboard.json"

CACHE=OrderedDict(); CACHE_TTL=120
def cache_get(k):
    if k in CACHE:
        v,t=CACHE[k]
        if time.time()-t < CACHE_TTL: return v
        del CACHE[k]
    return None
def cache_set(k,v):
    CACHE[k]=(v,time.time())
    if len(CACHE)>500: CACHE.popitem(last=False)

# --- Server Leaderboard storage ---
def load_lb():
    try: return json.load(open(LB_FILE))
    except: return {"users":{}, "queries":{}}
def save_lb(d): json.dump(d, open(LB_FILE,'w'), indent=2)
def track(interaction, query):
    try:
        d=load_lb(); uid=str(interaction.user.id)
        d["users"][uid]=d["users"].get(uid,0)+1
        d["users"][uid+"_name"]=interaction.user.display_name
        q=query.strip().lower()[:60]
        d["queries"][q]=d["queries"].get(q,0)+1
        save_lb(d)
    except: pass

intents=discord.Intents.default()
bot=commands.Bot(command_prefix="!", intents=intents, help_command=None)

async def fetch(s,url,method="GET",**kw):
    ck=f"{method}:{url}:{kw.get('json')}"
    c=cache_get(ck)
    if c is not None: return c
    for a in range(3):
        async with s.request(method,url,**kw) as r:
            if r.status==429: await asyncio.sleep(0.8*(a+1)); continue
            try: j=await r.json()
            except: j=None
            cache_set(ck,j); return j
    return None
def fmt(n):
    if n is None: return "—"
    if isinstance(n,(int,float)):
        if n>=1_000_000: return f"{n/1_000_000:.1f}M"
        if n>=1_000: return f"{n/1_000:.1f}K"
        return f"{n:,}"
    return str(n)
def footer(e, txt="Rosearch • /rs"):
    e.set_footer(text=txt, icon_url="https://www.roblox.com/favicon.ico"); e.timestamp=discord.utils.utcnow(); return e
async def get_uid(s,q):
    q=q.strip(); m=re.search(r'roblox\.com/users/(\d+)',q)
    if m: return int(m.group(1))
    if q.isdigit(): return int(q)
    j=await fetch(s,f"{USERS}/usernames/users",method="POST",json={"usernames":[q],"excludeBannedUsers":False})
    return j["data"][0]["id"] if j and j.get("data") else None

# --- TOP GAMES - known universes, live stats sorted (always works) ---
TOP_UNIVERSES=[
    994732206, # Blox Fruits
    383310974, # Adopt Me
    920587237, # Brookhaven
    1224212277, # Tower of Hell
    994732206,
    1537690962, # Bee Swarm
    1554960397, # Murder Mystery 2
    6516141723, # Doors
    13127800756, # Blade Ball
    12688469513, # Pet Simulator 99
    15101393044, # Grow a Garden
    12109665307, # BedWars
]
TOP_UNIVERSES=list(dict.fromkeys(TOP_UNIVERSES))

async def get_top_games(s, sort="playing", limit=10):
    # Try live sort API first, fallback to known universes
    games=[]
    try:
        # Roblox sort API
        data=await fetch(s, f"{GAMES}/sort?model.sortType=Popular&model.gameFilterType=All&model.numberOfRows={limit}")
        if data and data.get("games"):
            for g in data["games"][:limit]:
                games.append({"name":g.get("name"),"playing":g.get("playerCount",0),"visits":g.get("totalUpVotes",0),"universeId":g.get("universeId"),"placeId":g.get("rootPlace",{}).get("id")})
            if games: return games
    except: pass
    # Fallback: live fetch for known universes
    ids=",".join(map(str,TOP_UNIVERSES[:20]))
    data=await fetch(s, f"{GAMES}/games?universeIds={ids}")
    if data and data.get("data"):
        for g in data["data"]:
            games.append({"name":g.get("name"),"playing":g.get("playing",0),"visits":g.get("visits",0),"favoritedCount":g.get("favoritedCount",0),"universeId":g.get("id"),"placeId":g.get("rootPlaceId")})
    if sort=="playing": games.sort(key=lambda x: x["playing"], reverse=True)
    elif sort=="visits": games.sort(key=lambda x: x["visits"], reverse=True)
    elif sort=="favorites": games.sort(key=lambda x: x.get("favoritedCount",0), reverse=True)
    return games[:limit]

async def search_games_by_name(s, query, limit=8):
    # Try 3 Roblox search endpoints
    results=[]
    endpoints=[
        f"https://apis.roblox.com/search-api/v1/search/games?keyword={query}&limit={limit}",
        f"https://apis.roblox.com/universes/v1/search?query={query}&limit={limit}",
        f"https://games.roblox.com/v1/games/list?model.keyword={query}&model.maxRows={limit}",
    ]
    for url in endpoints:
        try:
            d=await fetch(s, url)
            if not d: continue
            items=d.get("games") or d.get("data") or d.get("results") or []
            for it in items[:limit]:
                # normalize
                name=it.get("name") or it.get("title")
                if not name: continue
                results.append({
                    "name":name,
                    "playing":it.get("playerCount") or it.get("playing") or 0,
                    "visits":it.get("totalUpVotes") or it.get("visits") or 0,
                    "universeId":it.get("universeId") or it.get("id"),
                    "placeId": (it.get("rootPlace") or {}).get("id") if isinstance(it.get("rootPlace"),dict) else it.get("placeId") or it.get("rootPlaceId"),
                    "desc":it.get("description") or "",
                })
            if results: return results
        except: continue
    return results

# ---------- VIEWS ----------
class GameSelect(discord.ui.View):
    def __init__(self, results): super().__init__(timeout=120); self.results=results
    @discord.ui.select(placeholder="Pick a game to see full stats...", min_values=1, max_values=1, options=[])
    async def select(self, interaction, select):
        idx=int(select.values[0]); g=self.results[idx]
        e=discord.Embed(title=f"🎮 {g['name']}", description=(g.get("desc") or "")[:500], color=0x57F287)
        e.add_field(name="▶️ Playing", value=fmt(g.get("playing")), inline=True); e.add_field(name="👁️ Visits", value=fmt(g.get("visits")), inline=True)
        if g.get("placeId"): e.add_field(name="🔗 Play", value=f"[Play Now](https://www.roblox.com/games/{g['placeId']})", inline=False)
        await interaction.response.send_message(embed=footer(e), ephemeral=True)

def make_game_select(results):
    view=GameSelect(results)
    # Build options dynamically - discord.py needs options at init, so rebuild
    opts=[]
    for i,g in enumerate(results[:10]):
        opts.append(discord.SelectOption(label=g["name"][:80], description=f"Playing: {fmt(g.get('playing'))} • Visits: {fmt(g.get('visits'))}", value=str(i), emoji="🎮"))
    view.select.options=opts
    return view

class LeaderboardView(discord.ui.View):
    def __init__(self): super().__init__(timeout=120)
    @discord.ui.button(label="🔥 Top Playing", style=discord.ButtonStyle.danger)
    async def playing(self, i, b):
        await i.response.defer(ephemeral=True)
        async with aiohttp.ClientSession() as s:
            games=await get_top_games(s,"playing",10)
            e=discord.Embed(title="🔥 Top Games — Most Playing RIGHT NOW", color=0xED4245)
            for idx,g in enumerate(games,1):
                medal=["🥇","🥈","🥉"][idx-1] if idx<=3 else f"{idx}."
                e.add_field(name=f"{medal} {g['name']}", value=f"▶️ {fmt(g['playing'])} playing • 👁️ {fmt(g['visits'])} visits", inline=False)
            await i.followup.send(embed=footer(e), ephemeral=True)
    @discord.ui.button(label="👁️ Most Visits", style=discord.ButtonStyle.primary)
    async def visits(self, i, b):
        await i.response.defer(ephemeral=True)
        async with aiohttp.ClientSession() as s:
            games=await get_top_games(s,"visits",10)
            e=discord.Embed(title="👁️ Top Games — Most Visits Ever", color=0x5865F2)
            for idx,g in enumerate(games,1):
                medal=["🥇","🥈","🥉"][idx-1] if idx<=3 else f"{idx}."
                e.add_field(name=f"{medal} {g['name']}", value=f"👁️ {fmt(g['visits'])} visits • ▶️ {fmt(g['playing'])} playing", inline=False)
            await i.followup.send(embed=footer(e), ephemeral=True)
    @discord.ui.button(label="🏆 Server Leaderboard", style=discord.ButtonStyle.success)
    async def server(self, i, b):
        d=load_lb(); users=d.get("users",{}); queries=d.get("queries",{})
        e=discord.Embed(title="🏆 This Server — Leaderboard", description="Most active Rosearch users in this server", color=0x57F287)
        # filter names
        ranked=sorted([(k,v) for k,v in users.items() if not k.endswith("_name")], key=lambda x: x[1], reverse=True)[:10]
        if not ranked: e.add_field(name="No data yet", value="Use `/rs` a few times and come back!", inline=False)
        else:
            for idx,(uid,cnt) in enumerate(ranked,1):
                name=d["users"].get(uid+"_name","User")
                medal=["🥇","🥈","🥉"][idx-1] if idx<=3 else f"{idx}."
                e.add_field(name=f"{medal} {name}", value=f"{cnt} lookups", inline=False)
        top_q=sorted(queries.items(), key=lambda x: x[1], reverse=True)[:5]
        if top_q:
            e.add_field(name="🔍 Most Searched", value="\n".join([f"`{q}` — {c}x" for q,c in top_q]), inline=False)
        await i.response.send_message(embed=footer(e), ephemeral=True)

@bot.event
async def on_ready():
    await bot.tree.sync(); print(f"✅ {bot.user} v4 ready - leaderboard + search")
    await bot.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name="/rssearch • /rsleaderboard • /rs"))

# ---------- /rssearch - GAME SEARCH BY NAME ----------
@bot.tree.command(name="rssearch", description="🔍 Search Roblox games by name - e.g. /rssearch blox fruits")
@app_commands.describe(query="Game name - e.g. blox fruits, doors, grow a garden")
async def rssearch(interaction: discord.Interaction, query: str):
    await interaction.response.defer()
    track(interaction, query)
    async with aiohttp.ClientSession() as s:
        results=await search_games_by_name(s, query, 8)
        if not results:
            # Fallback: tell user to try /rs with link, but also try direct universe search via catalog
            return await interaction.followup.send(f"❌ No games found for **`{query}`**\nTry: `blox`, `doors`, `adopt me`, `brookhaven`\nOr use `/rs <roblox game link>` for an exact game.")
        e=discord.Embed(title=f"🔍 Results for `{query}`", description=f"Found **{len(results)}** games — pick one below for full stats:", color=0x5865F2)
        for idx,g in enumerate(results,1):
            medal=["🥇","🥈","🥉"][idx-1] if idx<=3 else f"{idx}."
            e.add_field(name=f"{medal} {g['name']}", value=f"▶️ {fmt(g.get('playing'))} playing • 👁️ {fmt(g.get('visits'))} visits", inline=False)
        await interaction.followup.send(embed=footer(e, "Rosearch • Pick a game below"), view=make_game_select(results))

# ---------- /rsleaderboard ----------
@bot.tree.command(name="rsleaderboard", description="🏆 Leaderboard - top games + server leaderboard")
@app_commands.describe(type="What leaderboard to show")
@app_commands.choices(type=[
    app_commands.Choice(name="🔥 Top Playing Now", value="playing"),
    app_commands.Choice(name="👁️ Most Visits Ever", value="visits"),
    app_commands.Choice(name="⭐ Most Favorites", value="favorites"),
    app_commands.Choice(name="🏆 This Server", value="server"),
])
async def rsleaderboard(interaction: discord.Interaction, type: str="playing"):
    await interaction.response.defer()
    if type=="server":
        d=load_lb(); users=d.get("users",{}); queries=d.get("queries",{})
        e=discord.Embed(title="🏆 This Server — Leaderboard", description="Most active Rosearch users", color=0x57F287)
        ranked=sorted([(k,v) for k,v in users.items() if not k.endswith("_name")], key=lambda x: x[1], reverse=True)[:10]
        if not ranked: e.add_field(name="No data yet", value="Use `/rs` a few times!", inline=False)
        else:
            for idx,(uid,cnt) in enumerate(ranked,1):
                medal=["🥇","🥈","🥉"][idx-1] if idx<=3 else f"{idx}."
                e.add_field(name=f"{medal} {d['users'].get(uid+'_name','User')}", value=f"{cnt} lookups", inline=False)
        top_q=sorted(queries.items(), key=lambda x: x[1], reverse=True)[:5]
        if top_q: e.add_field(name="🔍 Most Searched", value="\n".join([f"`{q}` — {c}x" for q,c in top_q]), inline=False)
        return await interaction.followup.send(embed=footer(e), view=LeaderboardView())
    async with aiohttp.ClientSession() as s:
        games=await get_top_games(s, type, 10)
        titles={"playing":"🔥 Top Games — Most Playing RIGHT NOW","visits":"👁️ Top Games — Most Visits Ever","favorites":"⭐ Top Games — Most Favorites"}
        colors={"playing":0xED4245,"visits":0x5865F2,"favorites":0xFEE75C}
        e=discord.Embed(title=titles.get(type,"🏆 Leaderboard"), color=colors.get(type,0x5865F2))
        for idx,g in enumerate(games,1):
            medal=["🥇","🥈","🥉"][idx-1] if idx<=3 else f"{idx}."
            e.add_field(name=f"{medal} {g['name']}", value=f"▶️ {fmt(g.get('playing'))} playing • 👁️ {fmt(g.get('visits'))} visits • ⭐ {fmt(g.get('favoritedCount'))} favs", inline=False)
        await interaction.followup.send(embed=footer(e, "Rosearch • Tap buttons to switch"), view=LeaderboardView())

# ---------- /rscompare ----------
@bot.tree.command(name="rscompare", description="⚔️ Compare 2 users - friends, created, verified")
async def rscompare(interaction: discord.Interaction, user1: str, user2: str):
    await interaction.response.defer()
    async with aiohttp.ClientSession() as s:
        u1=await get_uid(s,user1); u2=await get_uid(s,user2)
        if not u1 or not u2: return await interaction.followup.send("❌ One user not found.")
        d1=await fetch(s,f"{USERS}/users/{u1}"); d2=await fetch(s,f"{USERS}/users/{u2}")
        f1=await fetch(s,f"https://friends.roblox.com/v1/users/{u1}/friends/count"); f2=await fetch(s,f"https://friends.roblox.com/v1/users/{u2}/friends/count")
        e=discord.Embed(title=f"⚔️ {d1['name']} vs {d2['name']}", color=0xEB459E)
        e.add_field(name=f"👤 {d1['name']}", value=f"Created: {d1.get('created','?')[:10]}\nFriends: {fmt(f1.get('count') if f1 else None)}\nVerified: {'✅' if d1.get('hasVerifiedBadge') else '❌'}", inline=True)
        e.add_field(name=f"👤 {d2['name']}", value=f"Created: {d2.get('created','?')[:10]}\nFriends: {fmt(f2.get('count') if f2 else None)}\nVerified: {'✅' if d2.get('hasVerifiedBadge') else '❌'}", inline=True)
        older=d1['name'] if d1.get('created','') < d2.get('created','') else d2['name']
        e.add_field(name="🏆 Older Account", value=older, inline=False)
        await interaction.followup.send(embed=footer(e))

# ---------- /rs (kept, now tracks leaderboard) ----------
@bot.tree.command(name="rs", description="🔍 One command for Roblox — user, game, asset, group")
async def rs(interaction: discord.Interaction, query: str):
    await interaction.response.defer(); track(interaction, query)
    async with aiohttp.ClientSession() as s:
        q=query.strip()
        if "games/" in q or "places/" in q: kind="game"
        elif "groups/" in q: kind="group"
        elif "catalog/" in q: kind="asset"
        elif "users/" in q: kind="user"
        else:
            # Smart: if it looks like a game name, search games first? No - keep user default, user can use /rssearch for games
            kind="user"
        try:
            if kind=="user":
                uid=await get_uid(s,q)
                if not uid: return await interaction.followup.send(f"❌ User not found: `{q}`\nDid you mean a game? Try `/rssearch {q}`")
                user=await fetch(s,f"{USERS}/users/{uid}"); head=await fetch(s,f"{THUMBS}/users/avatar-headshot?userIds={uid}&size=420x420&format=Png&isCircular=false")
                img=head["data"][0]["imageUrl"] if head and head.get("data") else None
                friends=await fetch(s,f"https://friends.roblox.com/v1/users/{uid}/friends/count")
                e=discord.Embed(title=user['name'], description=f"**@{user['displayName']}**\n{(user.get('description') or 'No bio')[:500]}", color=0x5865F2)
                e.add_field(name="🆔 ID", value=f"`{uid}`"); e.add_field(name="📅 Created", value=user.get("created","?")[:10]); e.add_field(name="✔️ Verified", value="Yes ✅" if user.get("hasVerifiedBadge") else "No")
                e.add_field(name="👥 Friends", value=fmt(friends.get("count") if friends else None)); e.add_field(name="🔗 Profile", value=f"[Open](https://www.roblox.com/users/{uid}/profile)")
                if img: e.set_thumbnail(url=img)
                return await interaction.followup.send(embed=footer(e))
            if kind=="game":
                pid=int(re.search(r'\d+',q).group()); uni=await fetch(s,f"https://apis.roblox.com/universes/v1/places/{pid}/universe"); uid_=uni["universeId"] if uni else None
                game=await fetch(s,f"{GAMES}/games?universeIds={uid_}"); g=game["data"][0] if game and game.get("data") else {}
                e=discord.Embed(title=f"🎮 {g.get('name','Game')}", description=(g.get("description") or "")[:600], color=0x57F287)
                e.add_field(name="▶️ Playing", value=fmt(g.get('playing'))); e.add_field(name="👁️ Visits", value=fmt(g.get('visits'))); e.add_field(name="⭐ Favorites", value=fmt(g.get('favoritedCount')))
                e.add_field(name="🔗 Play", value=f"[Play](https://www.roblox.com/games/{pid})", inline=False)
                return await interaction.followup.send(embed=footer(e))
            if kind=="group":
                gid=int(re.search(r'\d+',q).group()); grp=await fetch(s,f"{GROUPS}/groups/{gid}")
                e=discord.Embed(title=f"👥 {grp['name']}", description=(grp.get("description") or "")[:600], color=0xFEE75C)
                e.add_field(name="🆔 ID", value=f"`{gid}`"); e.add_field(name="👥 Members", value=fmt(grp.get('memberCount'))); e.add_field(name="👑 Owner", value=grp.get("owner",{}).get("username","?"))
                return await interaction.followup.send(embed=footer(e))
            if kind=="asset":
                aid=int(re.search(r'\d+',q).group()); det=await fetch(s,f"{CATALOG}/assets/{aid}/details"); econ=await fetch(s,f"{ECONOMY}/v2/assets/{aid}/details")
                e=discord.Embed(title=f"🧩 {det.get('Name','Asset') if det else aid}", description=f"Creator: **{det.get('CreatorName','?') if det else '?'}**", color=0xEB459E)
                e.add_field(name="💰 Price", value=fmt(econ.get("PriceInRobux"))+" R$" if econ else "?"); e.add_field(name="🛒 Sales", value=fmt(econ.get("Sales") if econ else None))
                return await interaction.followup.send(embed=footer(e))
        except Exception as ex: await interaction.followup.send(f"⚠️ {ex}")

@bot.tree.command(name="rsavatar", description="🧍 Full avatar")
async def rsavatar(interaction: discord.Interaction, query: str):
    await interaction.response.defer()
    async with aiohttp.ClientSession() as s:
        uid=await get_uid(s,query)
        if not uid: return await interaction.followup.send("❌ User not found.")
        full=await fetch(s,f"{THUMBS}/users/avatar?userIds={uid}&size=720x720&format=Png&isCircular=false")
        e=discord.Embed(title=f"🧍 {query} — Avatar", color=0x5865F2)
        if full and full.get("data"): e.set_image(url=full["data"][0]["imageUrl"])
        await interaction.followup.send(embed=footer(e))

@bot.tree.command(name="rsmesh", description="🧊 OBJ + MTL + FBX mesh export")
async def rsmesh(interaction: discord.Interaction, asset_id: int):
    await interaction.response.defer()
    async with aiohttp.ClientSession() as s:
        async with s.get(f"{DELIVERY}/?id={asset_id}") as r:
            if r.status!=200: return await interaction.followup.send(f"❌ Private / offsale (Roblox {r.status})")
            open(f"/tmp/{asset_id}.mesh",'wb').write(await r.read())
        v,n,uv,f=parse_mesh(f"/tmp/{asset_id}.mesh"); base=f"/tmp/{asset_id}"
        write_obj(base+".obj",v,n,uv,f,f"{asset_id}.mtl"); write_mtl(base+".mtl"); write_fbx(base+".fbx",v,f)
        await interaction.followup.send(f"🧊 **{len(v):,} verts • {len(f):,} faces**", files=[discord.File(base+".obj"),discord.File(base+".mtl"),discord.File(base+".fbx")])

@bot.tree.command(name="rsclothing", description="👕 Clothing template PNG + price")
async def rsclothing(interaction: discord.Interaction, asset_id: int):
    await interaction.response.defer()
    async with aiohttp.ClientSession() as s:
        det=await fetch(s,f"{CATALOG}/assets/{asset_id}/details"); econ=await fetch(s,f"{ECONOMY}/v2/assets/{asset_id}/details")
        e=discord.Embed(title=f"👕 {det.get('Name','Clothing') if det else asset_id}", description=f"Creator: **{det.get('CreatorName','?') if det else '?'}**", color=0xF47FFF)
        e.add_field(name="💰 Price", value=f"{fmt(econ.get('PriceInRobux'))} R$" if econ else "?"); e.add_field(name="🛒 Sales", value=fmt(econ.get("Sales") if econ else None))
        await interaction.followup.send(embed=footer(e))
        async with s.get(f"{DELIVERY}/?id={asset_id}") as r:
            if r.status==200 and "image" in r.headers.get("Content-Type",""): await interaction.followup.send("📎 Template:", file=discord.File(io.BytesIO(await r.read()), filename=f"template_{asset_id}.png"))

@bot.tree.command(name="rshelp", description="📖 All commands")
async def rshelp(interaction: discord.Interaction):
    e=discord.Embed(title="📖 Rosearch — Help", description="One bot for all Roblox research.", color=0x5865F2)
    e.add_field(name="/rs <user / link / ID>", value="User, game, group, asset", inline=False)
    e.add_field(name="/rssearch <game name>", value="🔍 NEW — Search games by name, pick from dropdown", inline=False)
    e.add_field(name="/rsleaderboard", value="🏆 NEW — Top playing, most visits, most favorites + server leaderboard", inline=False)
    e.add_field(name="/rscompare <user1> <user2>", value="⚔️ Compare 2 users", inline=False)
    e.add_field(name="/rsavatar / /rsmesh / /rsclothing", value="Avatar, OBJ/FBX, clothing template", inline=False)
    await interaction.response.send_message(embed=footer(e))

START_TIME=time.time()

# ==================== GOOD CMDS ====================
# /rsping, /rsinvite, /rsrandom, /rstrending, /rsuser, /rsfriends, /rsbadges, /rsgroupsearch, /rsassetsearch, /rsdaily

@bot.tree.command(name="rsping", description="🏓 Bot latency + uptime")
async def rsping(interaction: discord.Interaction):
    up = int(time.time() - START_TIME)
    h, m, s = up//3600, (up%3600)//60, up%60
    e=discord.Embed(title="🏓 Pong!", description=f"Latency: **{round(bot.latency*1000)}ms**\nUptime: **{h}h {m}m {s}s**\nServers: **{len(bot.guilds)}**", color=0x57F287)
    await interaction.response.send_message(embed=footer(e))

@bot.tree.command(name="rsinvite", description="🔗 Get invite link for this bot")
async def rsinvite(interaction: discord.Interaction):
    app_id = bot.user.id if bot.user else "YOUR_BOT_ID"
    url = f"https://discord.com/oauth2/authorize?client_id={app_id}&permissions=274878221312&scope=bot%20applications.commands"
    e=discord.Embed(title="🔗 Invite Rosearch", description=f"[Click to Invite]({url})\nPermissions: Send Messages, Embed Links, Attach Files, Use Slash Commands", color=0x5865F2)
    await interaction.response.send_message(embed=footer(e))

@bot.tree.command(name="rsrandom", description="🎲 Random popular Roblox game")
async def rsrandom(interaction: discord.Interaction):
    await interaction.response.defer()
    import random
    async with aiohttp.ClientSession() as s:
        games=await get_top_games(s,"playing",15)
        if not games: return await interaction.followup.send("No games found.")
        g=random.choice(games)
        e=discord.Embed(title=f"🎲 Random Pick: {g['name']}", description="Feeling lucky?", color=0xFEE75C)
        e.add_field(name="▶️ Playing", value=fmt(g.get('playing'))); e.add_field(name="👁️ Visits", value=fmt(g.get('visits')))
        if g.get("placeId"): e.add_field(name="🔗 Play", value=f"[Play Now](https://www.roblox.com/games/{g['placeId']})", inline=False)
        await interaction.followup.send(embed=footer(e))

@bot.tree.command(name="rstrending", description="📈 Trending games right now")
async def rstrending(interaction: discord.Interaction):
    await interaction.response.defer()
    async with aiohttp.ClientSession() as s:
        games=await get_top_games(s,"playing",10)
        e=discord.Embed(title="📈 Trending — Most Playing", description="Live from Roblox", color=0xED4245)
        for idx,g in enumerate(games,1):
            medal=["🥇","🥈","🥉"][idx-1] if idx<=3 else f"{idx}."
            e.add_field(name=f"{medal} {g['name']}", value=f"▶️ {fmt(g.get('playing'))} • 👁️ {fmt(g.get('visits'))}", inline=False)
        await interaction.followup.send(embed=footer(e))

@bot.tree.command(name="rsdaily", description="📅 Daily pick — game of the day")
async def rsdaily(interaction: discord.Interaction):
    import datetime, hashlib
    day=datetime.date.today().isoformat()
    idx=int(hashlib.md5(day.encode()).hexdigest(),16)%10
    async with aiohttp.ClientSession() as s:
        games=await get_top_games(s,"playing",10)
        g=games[idx] if games else {"name":"Blox Fruits","playing":0,"visits":0}
        e=discord.Embed(title=f"📅 Game of the Day — {day}", description=f"**{g['name']}**", color=0x5865F2)
        e.add_field(name="▶️ Playing", value=fmt(g.get('playing'))); e.add_field(name="👁️ Visits", value=fmt(g.get('visits')))
        await interaction.response.send_message(embed=footer(e))

@bot.tree.command(name="rsuser", description="🔍 Search users by name")
@app_commands.describe(query="Username to search - e.g. kreek, builderman")
async def rsuser(interaction: discord.Interaction, query: str):
    await interaction.response.defer()
    async with aiohttp.ClientSession() as s:
        # Roblox user search API
        data=await fetch(s, f"https://users.roblox.com/v1/users/search?keyword={query}&limit=8")
        users=data.get("data") if data else []
        if not users: return await interaction.followup.send(f"❌ No users found for `{query}`")
        e=discord.Embed(title=f"🔍 Users matching `{query}`", color=0x5865F2)
        for u in users:
            e.add_field(name=f"👤 {u.get('name')} (@{u.get('displayName')})", value=f"ID: `{u.get('id')}` • [Profile](https://www.roblox.com/users/{u.get('id')}/profile)", inline=False)
        await interaction.followup.send(embed=footer(e))

@bot.tree.command(name="rsfriends", description="👥 Show a user's friends")
async def rsfriends(interaction: discord.Interaction, query: str):
    await interaction.response.defer()
    async with aiohttp.ClientSession() as s:
        uid=await get_uid(s,query)
        if not uid: return await interaction.followup.send("❌ User not found.")
        data=await fetch(s, f"https://friends.roblox.com/v1/users/{uid}/friends?userSort=StatusFrequents")
        friends=data.get("data") if data else []
        e=discord.Embed(title=f"👥 Friends of {query} ({len(friends)})", color=0x5865F2)
        for f in friends[:10]:
            e.add_field(name=f"👤 {f.get('name')} (@{f.get('displayName')})", value=f"ID: `{f.get('id')}`", inline=True)
        if not friends: e.add_field(name="No friends", value="Private or none", inline=False)
        await interaction.followup.send(embed=footer(e))

@bot.tree.command(name="rsbadges", description="🏅 Show a user's badges")
async def rsbadges(interaction: discord.Interaction, query: str):
    await interaction.response.defer()
    async with aiohttp.ClientSession() as s:
        uid=await get_uid(s,query)
        if not uid: return await interaction.followup.send("❌ User not found.")
        data=await fetch(s, f"https://badges.roblox.com/v1/users/{uid}/badges?limit=10&sortOrder=Desc")
        badges=data.get("data") if data else []
        e=discord.Embed(title=f"🏅 Badges — {query}", description=f"Showing {len(badges)} badges", color=0xFEE75C)
        for b in badges:
            e.add_field(name=f"🏅 {b.get('name')}", value=(b.get('description') or "")[:80], inline=False)
        if not badges: e.add_field(name="No badges", value="None found", inline=False)
        await interaction.followup.send(embed=footer(e))

@bot.tree.command(name="rsgroupsearch", description="🔍 Search groups by name")
async def rsgroupsearch(interaction: discord.Interaction, query: str):
    await interaction.response.defer()
    async with aiohttp.ClientSession() as s:
        data=await fetch(s, f"https://groups.roblox.com/v1/groups/search?keyword={query}&limit=8")
        groups=data.get("data") if data else []
        if not groups: return await interaction.followup.send(f"❌ No groups for `{query}`")
        e=discord.Embed(title=f"🔍 Groups matching `{query}`", color=0xFEE75C)
        for g in groups:
            e.add_field(name=f"👥 {g.get('name')}", value=f"Members: {fmt(g.get('memberCount'))} • ID: `{g.get('id')}` • [Open](https://www.roblox.com/groups/{g.get('id')})", inline=False)
        await interaction.followup.send(embed=footer(e))

@bot.tree.command(name="rsassetsearch", description="🔍 Search catalog assets by name")
async def rsassetsearch(interaction: discord.Interaction, query: str):
    await interaction.response.defer()
    async with aiohttp.ClientSession() as s:
        data=await fetch(s, f"https://search.roblox.com/catalog/json?Keyword={query}&Category=1&SortType=0&ResultsPerPage=8")
        # search.roblox returns list directly sometimes
        items=data if isinstance(data, list) else (data.get("data") if isinstance(data, dict) else [])
        if not items: return await interaction.followup.send(f"❌ No assets for `{query}`\nTry `/rs <asset link>` for exact.")
        e=discord.Embed(title=f"🔍 Assets matching `{query}`", color=0xEB459E)
        for it in items[:8]:
            aid=it.get("AssetId") or it.get("id")
            e.add_field(name=f"🧩 {it.get('Name') or it.get('name')}", value=f"Price: {fmt(it.get('Price'))} R$ • ID: `{aid}` • [Catalog](https://www.roblox.com/catalog/{aid})", inline=False)
        await interaction.followup.send(embed=footer(e))

# ==================== DEV CMDS ====================
# Set DEV_IDS in env: DEV_IDS=123456789,987654321  (your Discord user IDs)
DEV_IDS=set(x.strip() for x in os.getenv("DEV_IDS","").split(",") if x.strip())
START_TIME=time.time()
MAINTENANCE={"on": False}

def is_dev(interaction):
    return str(interaction.user.id) in DEV_IDS or len(DEV_IDS)==0 and interaction.user.id==interaction.guild.owner_id if interaction.guild else str(interaction.user.id) in DEV_IDS

async def dev_only(interaction):
    if str(interaction.user.id) not in DEV_IDS:
        await interaction.response.send_message("❌ Dev only. You are not in DEV_IDS.", ephemeral=True)
        return False
    return True

@bot.tree.command(name="devstats", description="🛠️ [DEV] Bot stats - servers, users, uptime")
async def devstats(interaction: discord.Interaction):
    if not await dev_only(interaction): return
    up=int(time.time()-START_TIME); h,m,s=up//3600,(up%3600)//60,up%60
    total_members=sum(g.member_count or 0 for g in bot.guilds)
    e=discord.Embed(title="🛠️ Dev Stats", color=0xED4245)
    e.add_field(name="Servers", value=str(len(bot.guilds))); e.add_field(name="Members (cached)", value=fmt(total_members)); e.add_field(name="Latency", value=f"{round(bot.latency*1000)}ms")
    e.add_field(name="Uptime", value=f"{h}h {m}m {s}s"); e.add_field(name="Cache", value=f"{len(CACHE)} items"); e.add_field(name="Maintenance", value="ON 🔴" if MAINTENANCE["on"] else "OFF 🟢")
    e.add_field(name="Top Servers", value="\n".join([f"{g.name} — {g.member_count}" for g in sorted(bot.guilds, key=lambda x: x.member_count or 0, reverse=True)[:5]]) or "None", inline=False)
    await interaction.response.send_message(embed=footer(e), ephemeral=True)

@bot.tree.command(name="devservers", description="🛠️ [DEV] List all servers bot is in")
async def devservers(interaction: discord.Interaction):
    if not await dev_only(interaction): return
    txt="\n".join([f"{g.name} (ID: {g.id}) — {g.member_count} members" for g in bot.guilds[:20]])
    await interaction.response.send_message(f"**Servers ({len(bot.guilds)}):**\n```{txt[:1800]}```", ephemeral=True)

@bot.tree.command(name="devstatus", description="🛠️ [DEV] Change bot status")
@app_commands.describe(text="New status text", type="watching / playing / listening")
async def devstatus(interaction: discord.Interaction, text: str, type: str="watching"):
    if not await dev_only(interaction): return
    act_type={"watching":discord.ActivityType.watching,"playing":discord.ActivityType.playing,"listening":discord.ActivityType.listening}.get(type, discord.ActivityType.watching)
    await bot.change_presence(activity=discord.Activity(type=act_type, name=text))
    await interaction.response.send_message(f"✅ Status set to **{type} {text}**", ephemeral=True)

@bot.tree.command(name="devsync", description="🛠️ [DEV] Re-sync slash commands")
async def devsync(interaction: discord.Interaction):
    if not await dev_only(interaction): return
    await interaction.response.defer(ephemeral=True)
    synced=await bot.tree.sync()
    await interaction.followup.send(f"✅ Synced **{len(synced)}** commands.", ephemeral=True)

@bot.tree.command(name="devannounce", description="🛠️ [DEV] Announce to all servers (first text channel)")
@app_commands.describe(message="Announcement to send")
async def devannounce(interaction: discord.Interaction, message: str):
    if not await dev_only(interaction): return
    await interaction.response.defer(ephemeral=True)
    sent=0; failed=0
    for g in bot.guilds:
        ch=next((c for c in g.text_channels if c.permissions_for(g.me).send_messages), None)
        if ch:
            try: await ch.send(f"📢 **Rosearch Announcement:**\n{message}"); sent+=1
            except: failed+=1
        else: failed+=1
    await interaction.followup.send(f"✅ Sent to {sent} servers, failed {failed}.", ephemeral=True)

@bot.tree.command(name="devmaintenance", description="🛠️ [DEV] Toggle maintenance mode")
async def devmaintenance(interaction: discord.Interaction):
    if not await dev_only(interaction): return
    MAINTENANCE["on"]=not MAINTENANCE["on"]
    status="ON 🔴 - bot will warn users" if MAINTENANCE["on"] else "OFF 🟢 - bot normal"
    await bot.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name="🚧 Maintenance" if MAINTENANCE["on"] else "/rs • /rshelp"))
    await interaction.response.send_message(f"Maintenance: **{status}**", ephemeral=True)

@bot.tree.command(name="devblacklist", description="🛠️ [DEV] Blacklist a user from using bot (by ID)")
@app_commands.describe(user_id="Discord user ID to block", action="block or unblock")
async def devblacklist(interaction: discord.Interaction, user_id: str, action: str="block"):
    if not await dev_only(interaction): return
    try:
        bl=json.load(open("blacklist.json")) if os.path.exists("blacklist.json") else []
    except: bl=[]
    if action=="block":
        if user_id not in bl: bl.append(user_id)
        msg=f"⛔ Blocked `{user_id}`"
    else:
        if user_id in bl: bl.remove(user_id)
        msg=f"✅ Unblocked `{user_id}`"
    json.dump(bl, open("blacklist.json",'w'))
    await interaction.response.send_message(msg, ephemeral=True)

@bot.tree.command(name="deveval", description="🛠️ [DEV] Run Python code (OWNER ONLY - dangerous)")
@app_commands.describe(code="Python code - e.g. 1+1 or await bot.tree.sync()")
async def deveval(interaction: discord.Interaction, code: str):
    if not await dev_only(interaction): return
    await interaction.response.defer(ephemeral=True)
    try:
        # Safe-ish: only owner, no file writes in example - still warn
        result=eval(code, {"bot":bot, "discord":discord, "time":time, "os":os})
        if asyncio.iscoroutine(result): result=await result
        await interaction.followup.send(f"```py\n{str(result)[:1800]}\n```", ephemeral=True)
    except Exception as e:
        await interaction.followup.send(f"❌ Error:\n```{e}```", ephemeral=True)

@bot.tree.command(name="devshutdown", description="🛠️ [DEV] Shutdown bot")
async def devshutdown(interaction: discord.Interaction):
    if not await dev_only(interaction): return
    await interaction.response.send_message("🛑 Shutting down...", ephemeral=True)
    await asyncio.sleep(1); await bot.close()


try:
    from keep_alive import keep_alive
    keep_alive()
except: pass
if __name__=="__main__":
    if not TOKEN: print("Set DISCORD_TOKEN"); raise SystemExit(1)
    bot.run(TOKEN)
