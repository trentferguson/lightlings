# Lightlings

A little companion for your Destiny 2 adventures.

Lightlings is an iPhone app that keeps a checklist of Destiny 2 content and gives you a small pixel companion that grows alongside you as you play. It syncs with your Bungie account, so your runs show up on their own.

> **Status:** in beta on TestFlight. An App Store release is planned.

<p align="center">
  <img src=".github/screenshots/home.png" width="240" alt="Home: your companion, its wish and weekly bounties">
  <img src=".github/screenshots/checklist.png" width="240" alt="The activities checklist">
  <img src=".github/screenshots/customize.png" width="240" alt="Customizing a companion">
</p>
<p align="center">
  <img src=".github/screenshots/expeditions.png" width="240" alt="Sending a fireteam on an expedition">
  <img src=".github/screenshots/collections.png" width="240" alt="The trinket collection">
  <img src=".github/screenshots/bond-up.png" width="240" alt="A Bond level-up celebration">
</p>

## What's in it

- **A checklist** of dungeons, exotic missions, lost sectors and more. Finishing them earns XP and levels you up.
- **Companions** that grow closer (Bond) every time you play with them equipped, and unlock new looks and traits.
- **Daily wishes and weekly bounties** for small goals to chase.
- **Expeditions**: send benched companions off on trips to bring back trinkets.
- **Seals and titles** to collect and wear.

## How it's built

- **App:** Expo (React Native) and TypeScript
- **Server:** Python with FastAPI and SQLite, syncing with the Bungie API
- **Content:** activities, companions, dialogue and rewards are plain YAML files in [`content/`](content/)

## Running it yourself

You can run your own server for just you. You'll need a [Bungie API app](https://www.bungie.net/en/Application) (Confidential, so you get refresh tokens).

```bash
cp .env.example .env      # add your Bungie API key, client id and secret
docker compose up -d      # starts the server on port 8000
docker compose exec lightlings python -m lightlings auth   # link your Bungie account
```

Then run the app from `app/` with `npx expo start` and open it in Expo Go. Set `EXPO_PUBLIC_API_URL` in `app/.env.local` to your server's address.

## Repo layout

| Folder | What's there |
|---|---|
| `app/` | The iPhone app |
| `lightlings/` | The server |
| `content/` | Game content (YAML and sprites) |
| `tests/` | Server tests |
| `deploy/` | The hosted production setup |
| `site/` | lightlings.app (landing, privacy and support pages) |

---

Lightlings is a fan-made app. It isn't affiliated with or endorsed by Bungie, Inc. Destiny, the Destiny logo, Bungie and the Bungie logo are trademarks of Bungie, Inc.
