# A/B tests for push notifications

How one announcement's notification is sent in several variants, compared, and its winner sent to everyone else. Open
it before changing `services/announcement_push_test.py`, its admin or what a push shows.

Staff do all of it on the announcement's page in the admin: the "A/B test" switch and the variants in the edit form's
Notification tab, "Start the A/B test" at the top, the results in the page's "A/B test" module, "Send B to the rest".

## How it works, and where it comes from

| Step | What we do | As in |
|---|---|---|
| Variants | Up to 10. A is the notification itself; B, C, … change its title, text, image, iPhone subtitle or Android accent color, and take the rest from A | OneSignal (10 variants), Firebase (a baseline and variants) |
| Who is in the test | A share of the matching phones (50% unless changed), picked at random and split evenly, all sent together | OneSignal, Braze, Firebase, Mailchimp |
| What is compared | The open rate: phones that opened it / phones it was sent to | Braze's and Mailchimp's default |
| The winner | After 4 hours (1 to 72) the best open rate goes to the phones left out; or staff pick, at any time | Braze (4 hours by default), OneSignal (by hand) |
| Is the difference real | "Clear" from 95% confidence against every other variant (two-proportion test, stricter with more variants) | Braze's chi-squared test |

A few choices of ours:

- **The split is even within Android and within iPhone**: their open rates differ, so an uneven deal would favor a
  variant.
- **No winner goes out between 22:00 and 8:00** (Romania's time) by itself, overdue or not: it waits for 8:00. An
  announcement that is hidden or has ended then sends nothing, and a winner a day late is left for staff to send.
- **The best open rate wins even when the difference isn't clear**: the rest must get one of them, and equals or no
  opens give A. The page says when it may be chance.
- **A notification is tested once.** What was sent can't be edited after, and there is no "send again".

## Who got what

`AnnouncementPushRecipient` has a row per phone of the test, written before anything is sent and stamped just before its
batch goes out. So a phone is in a test once (a unique constraint), a worker that stops halfway leaves phones without
the notification and never one with two, and the next run goes on with those left: `advance`, every minute, hands a
send stuck for 15 minutes to a worker again, while the announcement shows and for a day at most (an automatic winner
only by day). Then it stays stopped, and the page says so.

Firebase sends a batch's 500 messages side by side and raises for all of them when one breaks (Google's sign-in, say),
though others arrived. So we sign in before each batch, where a failure leaves every phone for the next run, and never
send again to a batch that broke: its phones are marked not delivered and left out of the open rate.

The phone is its `device_id`, never its `AppUsers` row: that row is deleted after a week and made again when the app
opens.

Who matches is asked again when the winner goes out: new phones are in, phones without a token are out. The rows are
deleted with the raw events, after 180 days; the counts stay on the variants and the test, and no winner can be sent
after that.

## Opens

The apps report `push_opened` with their device id (`POST /api/v1/announcements/events/`), in every version in the
stores. `record_opens` matches it to the phone's row and counts it once, for the variant it got. Nothing about the
variant is in the push, and the apps know nothing about tests.

## What each phone can show

| | Android | iPhone |
|---|---|---|
| Title, text | yes | yes |
| Image | yes | no: the app has no notification service extension to fetch it |
| Accent color | yes, the small icon | no |
| Subtitle | no | yes |

Variants that differ only in what one platform shows are the same on the other; the send dialog says so.

## Trying it locally

Without `FIREBASE_SERVICE_ACCOUNT_JSON` the admin says push isn't configured. The tests replace Firebase
(`FakeFcm` in `tests/test_announcement_push.py`): `tests/test_announcement_push_test.py` runs a whole test from the
admin page.
