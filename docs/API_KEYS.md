# 🔑 Getting your free API keys

Richard uses free online services for his brain, his ears and web searches. Each service gives you a free **API key**: a long password that lets Richard use your free account.

**You don't need all of them.** Here's what to get:

| Service | Do I need it? | What it does for Richard | Time |
|---|---|---|---|
| [Groq](#1-groq-start-here) | ✅ **Yes, start here** | Fast brain **and** hearing (speech-to-text) | 2 min |
| [NVIDIA](#2-nvidia) | 👍 Recommended | Backup brain that never hits a limit | 2 min |
| [Tavily](#3-tavily) | 👍 Recommended | Live web answers (news, sports, facts) | 1 min |
| [Google Gemini](#4-google-gemini) | Optional | Another backup, plus "what's on my screen?" | 2 min |
| [Cloudflare](#5-cloudflare-two-values) | Optional | Backup brain and hearing (needs **two** values) | 4 min |
| [OpenRouter](#6-openrouter) | Optional | Another backup brain | 2 min |
| [Spotify](#7-spotify-premium-only) | Optional, **Premium only** | Control your Spotify | 5 min |
| [xKiro](#8-xkiro-not-required) | ❌ **Not required** | Extra backup from a smaller provider | skip |

## How to add a key to Richard (the same for every key)

1. Open Richard's window and click the **⚙** (top right).
2. Go to the **API keys** tab.
3. Find the service and click in its empty box.
4. Paste the key: **Ctrl + V**.
5. Click the green **Lock in** button.
6. You'll see **✓ Key works!** The key is now hidden and saved safely.

Pasted the wrong thing? Click **Reset** and try again.

> 💡 **Tip:** most sites only show a key **once**. Paste it into Richard straight away. If you lose it, just make a new one.

---

## 1. Groq (start here)

Groq is Richard's main brain and his ears. **This key alone is enough to start using Richard.**

1. Go to **https://console.groq.com/keys**
2. Click **Sign in** (Google sign-in is easiest) or make an account.
3. Click **Create API Key**.
4. Type any name, e.g. `Richard`, and click **Submit**.
5. A key starting with **`gsk_`** appears. Click the **copy** button next to it.
6. Paste it into Richard under **Groq**, then click **Lock in**.

## 2. NVIDIA

A backup brain. When Groq is busy, NVIDIA answers instead.

1. Go to **https://build.nvidia.com/**
2. Click **Login** (top right) and make a free account (use **Sign in with Google** if you like).
3. Click your profile icon (top right) → **API Keys**. If you don't see that, click any AI model on the page and press **Get API Key**.
4. Click **Generate API Key**, then **Generate Key**.
5. Copy the key starting with **`nvapi-`**.
6. Paste it into Richard under **NVIDIA** → **Lock in**.

## 3. Tavily

Lets Richard search the web for live answers. Free for 1,000 searches a month, no card needed.

1. Go to **https://app.tavily.com/**
2. Sign up (Google sign-in works).
3. Your key is right there on the first page (the **Overview** dashboard), starting with **`tvly-`**. Click the **copy** icon next to it.
4. Paste it into Richard under **Tavily** → **Lock in**.

## 4. Google Gemini

Optional backup, and it powers *"Richard, what's on my screen?"*.

1. Go to **https://aistudio.google.com/apikey**
2. Sign in with your Google account and accept the terms if asked.
3. Click **Create API key**. If it asks for a project, pick the one it suggests.
4. Copy the key starting with **`AQ.`**.
5. Paste it into Richard under **Google Gemini** → **Lock in**.

---

## 5. Cloudflare (two values)

> ⚠️ **Cloudflare is different from the others: you need TWO things**
> - an **Account ID** (a 32-character code that identifies your account), **and**
> - an **API token** (the actual password).
>
> Richard has a separate box for each. Both must be filled in.

### Step A: make an account and open Workers AI
1. Go to **https://dash.cloudflare.com/sign-up** and create a free account (verify your email).
2. In the dashboard's left menu, click **AI** → **Workers AI**. You may need to click the menu's **☰** icon first. If you can't find it, use the search box at the top and type `Workers AI`.
3. Click **Use REST API**.

### Step B: copy the Account ID
4. On that page you'll see **Account ID** with a long code (32 letters and numbers).
5. Click **copy** next to it.
6. In Richard, under **Cloudflare**, paste it into the **Account ID** box → **Lock in**.
   Richard will say *"Now add the API token too."* That's expected.

### Step C: create and copy the API token
7. Back on the Cloudflare page, click **Create a Workers AI API Token**.
8. Leave everything as it is and click **Create API Token**.
9. **Copy the token now.** Cloudflare only shows it once.
10. In Richard, under **Cloudflare**, paste it into the **API token** box → **Lock in**.
11. You should see **✓ Key works!**

**Saw "✗ The token works, but not with that Account ID"?** Your Account ID was copied wrong, or the token was made without Workers AI permission. Click **Reset** on the wrong one and repeat that step.

---

## 6. OpenRouter

Optional backup brain.

1. Go to **https://openrouter.ai/keys**
2. Sign in (Google works).
3. Click **Create API Key**, give it any name and click **Create**.
4. Copy the key starting with **`sk-or-`**.
5. Paste it into Richard under **OpenRouter** → **Lock in**.

---

## 7. Spotify (Premium only)

> ⚠️ **You need Spotify Premium.** Spotify only lets apps control music for Premium accounts. With a free account this won't work, and that's Spotify's rule, not Richard's.
>
> ⚠️ **You have to make your own (free) "Spotify app".** This sounds technical, but it's just a form: copy exactly what's written below.
>
> ✅ **You also need the normal Spotify app** installed on this computer and signed in to your Premium account. Richard tells Spotify what to play, and Spotify plays it.

### Step A: create your Spotify app
1. Go to **https://developer.spotify.com/dashboard**. Type it exactly, or click the link.
2. Click **Log in** and sign in with your normal Spotify account.
3. If asked, accept the **Developer Terms**.
4. Click **Create app**.
5. Fill in the form **exactly** like this:
   - **App name:** `Richard`
   - **App description:** `My voice assistant`
   - **Redirect URI:** `http://127.0.0.1:8888/callback`, then **click the Add button** next to it.
     ⚠️ It must be `127.0.0.1`. `localhost` will **not** work.
   - **Which API/SDKs are you planning to use?** Tick **Web API**.
6. Tick the box agreeing to the terms, then click **Save**.

### Step B: copy the Client ID
7. You're now on your app's page. Click **Settings** (top right).
8. Find **Client ID** (a 32-character code) and copy it. You do **not** need the "Client secret".
9. In Richard, click the **⚙** → **API keys**, scroll down to **Spotify**, paste it into the **Client ID** box → **Lock in**.

### Step C: connect
10. Click **Connect Spotify** in Richard.
11. A Spotify page opens in your browser. Click **Agree**.
12. You'll see *"Richard is connected to Spotify."* Close that tab. Richard's Settings now says **Spotify: connected**. Done!

Try it: *"Richard, play Mr Brightside on Spotify."* If Spotify isn't open, Richard opens it for you.

**Spotify says "INVALID_CLIENT: Invalid redirect URI"?** The Redirect URI in step 5 isn't exactly `http://127.0.0.1:8888/callback` (or, if you changed Richard's login port, the address Richard shows under Spotify). Go to your app's **Settings** → **Edit**, fix it, and click **Save**.

**Nothing opens when you click Connect Spotify, or Richard says the port is already being used?** Another program on your PC is using port 8888. In Richard, under **Spotify**, change **Login port** to another number (for example `8889`). Richard shows the new address underneath, like `http://127.0.0.1:8889/callback`: add that to your Spotify app's **Redirect URIs** (**Settings** → **Edit** → add → **Save**), then press **Connect Spotify** again.

**Richard says "Spotify Premium is required"?** Your account is on Spotify Free. Spotify only allows remote control for Premium, so there's no way around it. Everything else in Richard still works.

**Richard says "Spotify isn't playing on any device"?** Open the Spotify app on this computer, play any song for a second, then ask again.

**Clicked Connect Spotify but nothing opened?** Make sure you pressed **Lock in** on the Client ID first, then try again.

**Spotify says the user isn't registered?** In your Spotify app's **Settings** → **User Management**, add the email address of your Spotify account.

---

## 8. xKiro (not required)

> ❌ **You do not need this.** xKiro is a smaller, less-established AI provider. Richard supports it as an extra backup only for people who already use it. **If you don't know what it is, skip it.**

If you already have an xKiro account: copy your API key from your xKiro dashboard, paste it under **xKiro** and press **Lock in**.

---

## Your own AI server (optional)

> 🧪 **For tinkerers.** You don't need this. It's for people who want to run an AI model on their own computer, or use a different AI service.

Richard can talk to any **OpenAI-compatible** server: [Ollama](https://ollama.com), [LM Studio](https://lmstudio.ai), llama.cpp's server, vLLM, LocalAI, or an online service that offers an OpenAI-style API.

1. Start your server and load a model. For example with Ollama: install it, then run `ollama pull qwen2.5:7b`.
2. In Richard, click the **⚙** → **API keys**, and scroll to the bottom: **Your own AI server**.
3. **Server address:**
   - Ollama: `http://localhost:11434/v1`
   - LM Studio: `http://localhost:1234/v1` (turn on its server in the Developer tab first)
   - Anything else: the address its docs give for the "OpenAI-compatible API", usually ending in `/v1`.
4. **API key:** leave it empty for local servers. Only online services need one.
5. Press **Find models**, then pick a model from the list.
6. Leave **Try this one first** ticked to use your model for everything, or untick it to use it only when the free services are busy.
7. Press **Save**. It works straight away, no restart needed.

> ⚠️ **Pick a model that supports "tool calling"** (for example Qwen 2.5 or 3, Llama 3.1 or newer, Mistral Nemo). Richard uses tools to actually *do* things like open apps and set timers. A model without tool support can chat, but can't do anything. Small models (under ~7B) also get confused more often.

**"Couldn't reach" the server?** Make sure it's running and the address and port are right. **"Has no models loaded"?** Load or download a model in your server first.

To stop using it, press **Remove**.

---

## Still stuck?

- Double-check you copied the **whole** key, with no spaces at the start or end.
- Most problems are fixed by clicking **Reset** and making a brand-new key.
- [Ask for help](https://github.com/KappinChromie/Richard-computer-assistant/issues/new/choose). **Never post your actual keys anywhere public.**
