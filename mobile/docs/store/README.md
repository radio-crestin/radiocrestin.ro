# Store listings for the TVs

The texts and pictures the App Store and Google Play ask for so the TV apps are offered under the one
Radio Crestin listing. Open it when you fill in or update a store's TV page. How to upload the builds:
[`../releasing.md`](../releasing.md#one-app-per-store-phone-and-tv).

The stores' language is Romanian, so the texts are too.

## App Store: the tvOS version

The Apple TV app is the **tvOS App** in the sidebar of the same Radio Crestin app in App Store Connect. It has
its own description, pictures and review; name, category, price, age rating and privacy answers are shared
with the iPhone app.

- **Pictures** (`app-store/`, 3840 × 2160 JPEG): `1-home`, `2-station`, `3-resting`. Apple takes
  1 to 10.
- **Keywords** (at most 100 characters):

  ```text
  radio,crestin,crestine,muzica,predici,rugaciune,biblie,evanghelie,lauda,inchinare,live,rve
  ```

- **Description:**

  ```text
  Radio Crestin aduce radiourile creștine pe televizorul tău: muzică, predici și emisiuni în direct, gratuit și fără reclame.

  • Alegi un post și pornește imediat, cu melodia și artistul pe tot ecranul.
  • Posturile stau pe rânduri: favoritele tale, „Pentru tine” și categoriile.
  • Următorul și anteriorul te duc prin toate posturile, fără să te întorci la listă.
  • Când lași telecomanda, ecranul se odihnește: fotografii din natură, ora și versetul zilei.
  • Șemineul, pentru serile liniștite.
  • Radioul se aude mai departe și când ieși pe ecranul principal.
  • Pune Radio Crestin în rândul de sus și îți vezi acolo posturile favorite.

  Aceeași aplicație o ai și pe iPhone, iPad și Mac.

  Îți dorim audiție plăcută!
  ```

- **Notes for the reviewer** (App Review Information):

  ```text
  Free internet radio for Romanian Christian stations. No account or sign-in is needed. Press any station on the home screen to play it; Back returns to the list, and Play/Pause works everywhere. Audio keeps playing in the background. The Apple TV app lists only the stations that agreed to be on Apple TV.
  ```

## Google Play: Android TV

Android TV uses the phone's own app bundle. In Play Console the listing needs, under **Grow users → Store
presence → Main store listing**:

- **Android TV pictures** (`google-play/`, 1920 × 1080 JPEG): `1-home`, `2-station`, `3-resting`. At least one.
- **TV banner** (`google-play/tv-banner.png`, 1280 × 720).
- **Full description:** it must name Android TV. Add this paragraph:

  ```text
  Pe Android TV și Google TV: alegi postul din telecomandă, îl asculți pe tot ecranul cu melodia și artistul, iar când lași telecomanda, ecranul se odihnește cu fotografii din natură, ora și versetul zilei.
  ```

## Taking the pictures again

They are real screens, never mock-ups: Google refuses altered ones. Avoid a moment when a station sends a
garbled title.

- **Apple TV:** a Debug build on the Apple TV 4K simulator, `xcrun simctl io <id> screenshot`. The launch
  arguments that open each screen are in `apple_tv/RadioCrestinTV/Sources/State/DebugLaunch.swift`. Remove the
  transparency by saving as JPEG: `ffmpeg -i in.png -pix_fmt yuvj420p -q:v 3 out.jpg`.
- **Android TV:** a release build on a 1920 × 1080 Android TV emulator, `adb exec-out screencap -p`, saved as JPEG the same way.
