<div align="center">

<img src="docs/hero.svg" width="100%" alt="Drift"/>

# Drift

A music app for Android, for your own music server.
Your library, with the experience of a big streaming service.

[![Android](https://img.shields.io/badge/Android-7.0%2B-3DDC84?logo=android&logoColor=white)](#install)
[![License](https://img.shields.io/badge/license-GPL--3.0-8B5CF6)](LICENSE)
[![Release](https://img.shields.io/github/v/release/itsjustdeepred/drift?color=1FDF64&label=release&cacheSeconds=1800)](../../releases/latest)
[![Self-hosted](https://img.shields.io/badge/self--hosted-Navidrome%20%C2%B7%20Subsonic-222)](#the-stack)
[![Donate](https://img.shields.io/badge/donate-ETH-627EEA?logo=ethereum&logoColor=white)](#support)
[![Stars](https://img.shields.io/github/stars/itsjustdeepred/drift?style=flat&logo=github&color=FFC145&label=stars&cacheSeconds=3600)](../../stargazers)

[Why](#why) · [Screenshots](#screenshots) · [Drift or Drift Lite?](#compare) · [How it works](#how-it-works) · [The stack](#the-stack) · [Install](#install) · [FAQ](#faq)

<img src="docs/showcase.webp" width="100%" alt="Drift: library, album, home, player and synced lyrics"/>

</div>

> [!TIP]
> **Looking for an app that works on its own, with no server?** Try **[Drift Lite](https://github.com/itsjustdeepred/drift-lite)**:
> same look, nothing to set up. Install it and press play.

---

<a name="why"></a>
<img src="docs/sections/why.svg" width="100%" alt="Why Drift"/>

I have my music on a home server, and I wanted to listen to it the way I used to on the big paid streaming apps:
a home page that fills up by itself, daily mixes, a radio that starts from any song, new releases from the artists I
like, synced lyrics, the car, the speakers in the kitchen.

Drift is that app. With its companion server, **Undertow**, it gets very close to the paid services, with one
difference: the music is yours, it stays on your server, and when something is missing you can add it to your
library from the app.

<table>
<tr><td width="50%" valign="top"><img src="docs/features/server.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Your server</b><br/><sub>Navidrome or any Subsonic server, plus Jellyfin and Emby.</sub></td><td width="50%" valign="top"><img src="docs/features/mixes.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Made for you</b><br/><sub>Daily Mixes, Discover Weekly, Release Radar, On Repeat, rebuilt every night.</sub></td></tr>
<tr><td width="50%" valign="top"><img src="docs/features/radio.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Radio from any song</b><br/><sub>Endless mixes of songs that sound alike, from your library.</sub></td><td width="50%" valign="top"><img src="docs/features/missing.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Get what's missing</b><br/><sub>Search the whole catalog. Not in your library? One tap adds the song or the album.</sub></td></tr>
<tr><td width="50%" valign="top"><img src="docs/features/charts.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Charts and playlists</b><br/><sub>Charts and editorial playlists matched against your files.</sub></td><td width="50%" valign="top"><img src="docs/features/follow.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Follow playlists</b><br/><sub>Kept up to date every day, new songs downloaded if you want.</sub></td></tr>
<tr><td width="50%" valign="top"><img src="docs/features/releases.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>New releases</b><br/><sub>What your artists released, and which of those you don't have yet.</sub></td><td width="50%" valign="top"><img src="docs/features/lyrics.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Synced lyrics</b><br/><sub>Full screen, line by line. Fetched for your whole library.</sub></td></tr>
<tr><td width="50%" valign="top"><img src="docs/features/wave.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Waveforms</b><br/><sub>The seek bar shows the shape of the song.</sub></td><td width="50%" valign="top"><img src="docs/features/recognize.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Recognize songs</b><br/><sub>Tap the mic: play it, add it to a playlist, or download it.</sub></td></tr>
<tr><td width="50%" valign="top"><img src="docs/features/offline.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Offline</b><br/><sub>Keep songs, albums and playlists on the phone.</sub></td><td width="50%" valign="top"><img src="docs/features/quality.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Smart quality</b><br/><sub>Original files on Wi-Fi, lighter streams on mobile data. Your choice.</sub></td></tr>
<tr><td width="50%" valign="top"><img src="docs/features/auto.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Android Auto</b><br/><sub>Made for you, recents and playlists in the car. Voice search too.</sub></td><td width="50%" valign="top"><img src="docs/features/cast.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Speakers and Cast</b><br/><sub>Sonos (also grouped), DLNA and Chromecast, with the phone's volume keys.</sub></td></tr>
<tr><td width="50%" valign="top"><img src="docs/features/playlists.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Your playlists</b><br/><sub>Saved on your server, pinned and reordered in the app.</sub></td><td width="50%" valign="top"><img src="docs/features/themes.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Light, dark, true black</b><br/><sub>Follows your phone. Pick from 18 accent colors.</sub></td></tr>
<tr><td width="50%" valign="top"><img src="docs/features/languages.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Six languages</b><br/><sub>English, Italian, Spanish, French, German, Portuguese.</sub></td><td width="50%" valign="top"><img src="docs/features/updates.svg" width="24" height="24" align="top" alt=""/>&nbsp;&nbsp;<b>Updates in the app</b><br/><sub>New versions show up with a short changelog.</sub></td></tr>
</table>

<br/><br/>

<a name="screenshots"></a>
<img src="docs/sections/screenshots.svg" width="100%" alt="Screenshots"/>

<div align="center">

<img src="docs/gallery-1.webp" width="100%" alt="Home, mixes and search"/>
<img src="docs/gallery-2.webp" width="100%" alt="Library, album and playlist"/>
<img src="docs/gallery-3.webp" width="100%" alt="Artist, player and synced lyrics"/>
<img src="docs/gallery-4.webp" width="100%" alt="Playlists, settings and the light theme"/>

<sub>Everything in the screenshots is made up for the demo: artists, albums, lyrics and cover art are generated, not taken from any catalog.</sub>

</div>

<br/><br/>

<a name="compare"></a>
<img src="docs/sections/compare.svg" width="100%" alt="Drift or Drift Lite?"/>

Two apps with the same look, for two different needs.

| | **Drift Lite** | **Drift** |
|:--|:--|:--|
| **For** | Everyone | People with a music server |
| **Music from** | YouTube Music | Your Navidrome / Subsonic library |
| **Setup** | None | A server, optionally Undertow |
| **Account** | None | Your server login |
| **Home** | Charts, genres, new releases | Your mixes, radio, recents |
| **Missing music** | One search away | Downloaded into your library |
| **Offline, lyrics, Android Auto, Sonos** | Yes | Yes |
| **Price** | Free, no ads | Free, no ads |

You are looking at **Drift**. The one that needs no server is here: **[Drift Lite](https://github.com/itsjustdeepred/drift-lite)**.

<br/><br/>

<a name="how-it-works"></a>
<img src="docs/sections/how.svg" width="100%" alt="How it works"/>

Drift is the app; the rest runs at home, on a computer or NAS that stays on.

```
  Phone                       Your server
 ┌────────┐   stream    ┌──────────────┐   reads    ┌────────────────┐
 │ Drift  │ ◀─────────▶ │  Navidrome   │ ─────────▶ │ Your music     │
 │        │             └──────────────┘            │ folder         │
 │        │   extras    ┌──────────────┐   writes   │                │
 │        │ ◀─────────▶ │  Undertow    │ ─────────▶ │                │
 └────────┘             └──────┬───────┘            └────────────────┘
                               │ asks
                 ┌─────────────┼──────────────┐
           AudioMuse-AI      slskd          Lidarr
           (similar songs)   (single songs) (whole albums)
```

1. **Navidrome** (or another Subsonic server) serves your library. This is the only part Drift really needs.
2. **Undertow** adds what a music server doesn't have: the mixes, the charts and playlists, synced lyrics,
   waveforms, and the downloads of what's missing.
3. **AudioMuse-AI** listens to your library once and learns which songs sound alike: that's what powers the radio,
   the Daily Mixes and Discover Weekly.
4. **slskd** and **Lidarr** are where new music comes from: slskd for single songs in good quality, Lidarr for
   whole albums. Undertow can also fall back to YouTube Music when nothing else has the song.
5. New files land in your music folder, Navidrome sees them within a minute, and they show up in the app.

<br/><br/>

<a name="the-stack"></a>
<img src="docs/sections/stack.svg" width="100%" alt="The self-hosted stack"/>

> [!IMPORTANT]
> **This is a home-server project, not an app you install and forget.** Drift alone needs only a music server.
> The full experience is a small stack of five services that you set up, keep running and look after now and then.
> If you have run Docker containers before, plan an afternoon. If you haven't, start with Navidrome alone, or use
> [Drift Lite](https://github.com/itsjustdeepred/drift-lite).

### What you need

| | What for | Needed? |
|---|---|---|
| A computer or NAS that stays on | Runs everything. 4 GB of RAM is enough without AudioMuse-AI; with it, 8 GB and a few CPU cores. | **Yes** |
| Docker with Compose | Runs the services. | **Yes** |
| Your music, in a folder | Tagged files (artist, album, title). Any format Navidrome plays. | **Yes** |
| [Navidrome](https://www.navidrome.org) | Your music server. | **Yes** |
| A way to reach it from outside | A reverse proxy with HTTPS, or a VPN like Tailscale or WireGuard. Only if you listen away from home. | Recommended |
| [Undertow](undertow/) | Mixes, charts, lyrics, waveforms, downloads. Included in this repository. | Recommended |
| [AudioMuse-AI](https://github.com/NeptuneHub/AudioMuse-AI) | Songs that sound alike: radio and mixes. The first scan of a big library takes hours, or days. | Optional |
| [slskd](https://github.com/slskd/slskd) | Single songs from the Soulseek network. Needs a Soulseek account (free). | Optional |
| [Lidarr](https://lidarr.audio) | Whole albums. Needs a download client and an indexer, set up in Lidarr. | Optional |

### Start the stack

[`deploy/docker-compose.yml`](deploy/docker-compose.yml) has all of it. Navidrome and Undertow start by default;
AudioMuse-AI, slskd and Lidarr are turned on with profiles.

```bash
git clone https://github.com/itsjustdeepred/drift.git
cd drift/deploy
cp .env.example .env        # music folder, your user id, a long random token and the passwords
docker compose up -d                                   # Navidrome + Undertow
docker compose --profile audiomuse --profile soulseek --profile lidarr up -d   # everything
```

Then:

1. **Navidrome** at `http://<server>:4533`: create your user and wait for the first scan.
2. **Undertow** at `http://<server>:8095/settings`: enter the token from `.env` and press *Test Navidrome DB*: with
   this compose the paths are already right. Turn on the sources you use and save. Every setting is described in the
   [Undertow README](undertow/README.md).
3. **AudioMuse-AI** at `http://<server>:8000`: connect it to Navidrome and run the first analysis. Then install the
   [AudioMuse-AI plugin for Navidrome](https://github.com/NeptuneHub/AudioMuse-AI-NV-plugin), and in Undertow set
   *AudioMuse URL* to `http://audiomuse-flask:8000`.
4. **slskd** at `http://<server>:5030`: sign in with the web login from `.env`, create an API key in its options, and
   paste it in Undertow together with the address `http://slskd:5030`. Forward `SLSKD_LISTEN_PORT` on your router.
5. **Lidarr** at `http://<server>:8686`: add a download client and an indexer, then copy its API key
   (*Settings → General*) into Undertow with the address `http://lidarr:8686`.
6. In **Drift**: *Add a server* with your Navidrome address, user and password, then *Settings → Undertow* with
   `http://<server>:8095` and the token.

> [!NOTE]
> **About Soulseek.** Soulseek is a community of people sharing their own collections. Many users don't let
> you download from them unless you share something back, and some ask for a minimum number of files. If slskd
> shares nothing, many downloads will wait in a queue forever or be refused. Share at least part of your library
> (read-only is fine), and be patient: some songs take minutes, others never come.

<br/><br/>

<a name="install"></a>
<img src="docs/sections/install.svg" width="100%" alt="Install"/>

1. Download `Drift-<version>.apk` from the [latest release](../../releases/latest).
2. Open the file on your phone. Android will ask you to allow installs from that app: allow it.
3. Open Drift, tap *Add a server* and enter your server's address, user and password.

New versions install over the old one and keep your data.

<br/><br/>

<a name="build-from-source"></a>
<img src="docs/sections/build.svg" width="100%" alt="Build from source"/>

You need JDK 21 and the Android SDK (API 37).

```bash
git clone https://github.com/itsjustdeepred/drift.git
cd drift
./gradlew assembleTempusDebug      # APK in app/build/outputs/apk/tempus/debug/
./gradlew assembleTempusRelease    # signed only if a keystore is configured
```

The code is a fork of [Tempus](https://github.com/eddyizm/tempus). Drift is the `tempus` build flavor,
[Drift Lite](https://github.com/itsjustdeepred/drift-lite) the `lite` one. Undertow lives in [`undertow/`](undertow/).

<br/><br/>

<a name="privacy"></a>
<img src="docs/sections/privacy.svg" width="100%" alt="Privacy"/>

- No account with us, no analytics, no ads. The app talks to your server, and to the services you turn on.
- Your listening history stays on your server. Scrobbling to Last.fm or ListenBrainz is done by Navidrome, if you set it up there.
- The microphone is used only while you recognize a song. What leaves the phone is an audio fingerprint, not the recording.
- Undertow looks up music catalogs (titles, covers, charts) to match them with your library. It sends no data about you.

<br/><br/>

<a name="faq"></a>
<img src="docs/sections/faq.svg" width="100%" alt="FAQ"/>

<details>
<summary><img src="docs/faq-q.svg" height="20" align="top"/>&nbsp; <b>Is there a version without a server?</b></summary>
<br/>
<blockquote>
<p>Yes: <a href="https://github.com/itsjustdeepred/drift-lite"><strong>Drift Lite</strong></a>. Same look and feel, but it
needs nothing: no server, no account. It plays any song from online catalogs and keeps your playlists on the phone.</p>
<p>Pick Drift if you already have your music on a server, or want to build your own library. Pick Drift Lite if you
just want to press play.</p>
</blockquote>
</details>
<br/>

<details>
<summary><img src="docs/faq-q.svg" height="20" align="top"/>&nbsp; <b>Do I need the whole stack?</b></summary>
<br/>
<blockquote>
<p>No. Drift works with Navidrome alone, as a good-looking player for your library. Every other piece adds
something: Undertow the mixes, charts and lyrics; AudioMuse-AI the radio; slskd and Lidarr the downloads. Add them
when you want them.</p>
</blockquote>
</details>
<br/>

<details>
<summary><img src="docs/faq-q.svg" height="20" align="top"/>&nbsp; <b>Downloads from Soulseek never start.</b></summary>
<br/>
<blockquote>
<p>Most likely you aren't sharing anything: many Soulseek users only let people who share files download from them.
Share a folder in slskd and check that its listening port is reachable. Some songs simply aren't there: if YouTube
Music is enabled in Undertow, it is used as a fallback.</p>
</blockquote>
</details>
<br/>

<details>
<summary><img src="docs/faq-q.svg" height="20" align="top"/>&nbsp; <b>The radio and the mixes are empty.</b></summary>
<br/>
<blockquote>
<p>They need two things: AudioMuse-AI must have finished analysing your library, and Navidrome must have some
listening history. Mixes are rebuilt every night; you can rebuild them now from Undertow's settings page.</p>
</blockquote>
</details>
<br/>

<details>
<summary><img src="docs/faq-q.svg" height="20" align="top"/>&nbsp; <b>Will it ever cost money?</b></summary>
<br/>
<blockquote>
<p>No. Drift and Drift Lite are free and open source (GPL-3.0), and will stay that way: no paid version, no
subscriptions, no ads. Donations are welcome but never required.</p>
</blockquote>
</details>
<br/>

<details>
<summary><img src="docs/faq-q.svg" height="20" align="top"/>&nbsp; <b>Why isn't it on Google Play?</b></summary>
<br/>
<blockquote>
<p>Updates come from this page and arrive in the app. Google Play may come later.</p>
</blockquote>
</details>
<br/>

<br/><br/>

<a name="contributing"></a>
<img src="docs/sections/contributing.svg" width="100%" alt="Contributing"/>

Pull requests and suggestions are welcome. If something doesn't work or you have an idea, open an issue. For bigger
changes, open an issue first so we can talk about it.

<br/><br/>

<a name="support"></a>
<img src="docs/sections/support.svg" width="100%" alt="Support"/>

Drift is free and has no ads. If you'd like to say thanks, you can send something in ETH:

<table><tr>
<td><img src="docs/eth-qr.svg" width="150" alt="ETH address QR code"/></td>
<td><b>Ethereum (ETH)</b><br/><code>0x601987B3ACfe5F48a8a8e4958d4949a43d007464</code><br/><sub>The same address is in the app, under Settings → About.</sub></td>
</tr></table>

<br/><br/>

<a name="disclaimer"></a>
<img src="docs/sections/disclaimer.svg" width="100%" alt="Disclaimer"/>

Drift is a personal hobby project. It is not affiliated with or endorsed by any of the services or projects it works
with, and all trademarks belong to their owners.

Drift and Undertow don't host or share any music. Download only music you have the right to download, and follow
the terms of the services you enable and the laws where you live. All download sources in Undertow are off until you
turn them on. If you like an artist, support them: go to their concerts, buy their records.

The software comes with no warranty, see [LICENSE](LICENSE).

<br/><br/>

<a name="credits"></a>
<img src="docs/sections/credits.svg" width="100%" alt="Credits"/>

- [Tempus](https://github.com/eddyizm/tempus) and [Tempo](https://github.com/CappielloAntonio/tempo), the player it is built on
- [Navidrome](https://www.navidrome.org), the music server it was made for
- [AudioMuse-AI](https://github.com/NeptuneHub/AudioMuse-AI) for songs that sound alike
- [slskd](https://github.com/slskd/slskd), [Lidarr](https://lidarr.audio) and [yt-dlp](https://github.com/yt-dlp/yt-dlp) for downloads
- [LRCLIB](https://lrclib.net) for lyrics
- [AndroidX Media3](https://developer.android.com/media/media3) for playback and Android Auto
- [Material Symbols](https://fonts.google.com/icons) for the icons in this README (Apache 2.0)

<br/><br/>

<a name="license"></a>
<img src="docs/sections/license.svg" width="100%" alt="License"/>

GNU General Public License v3.0, like Tempus and Tempo. You can use, change and share the code, as long as what you
publish stays under the same license. Full text in [LICENSE](LICENSE).
