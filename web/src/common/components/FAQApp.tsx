import React, { type ReactNode } from "react";
import Announcements, { AnnouncementsProvider } from "@/components/Announcements";
import type { IAnnouncementsSnapshot } from "@/models/Announcement";
import ThemeToggle from "@/components/ThemeToggle";
import DownloadAppBanner from "@/components/DownloadAppBanner";
import FooterLinks from "@/components/FooterLinks";
import { ContextProvider } from "@/context/ContextProvider";
import styles from "../../pages/intrebari-frecvente/styles.module.scss";

interface FaqItem {
  question: string;
  answer: ReactNode;
}

const faqData: FaqItem[] = [
  {
    question: "Ce este Radio Creștin?",
    answer:
      "Pe Radio Creștin (radiocrestin.ro) poți asculta gratuit posturi de radio creștine din România și din alte țări. Găsești muzică, predici, emisiuni și alte programe de zidire sufletească.",
  },
  {
    question: "Pot asculta gratuit?",
    answer:
      "Da. Poți asculta toate posturile de pe Radio Creștin fără cont și fără abonament.",
  },
  {
    question: "Cum ascult un post de radio?",
    answer:
      "Pe pagina principală, apasă pe postul pe care vrei să îl asculți. Redarea începe automat. Poți să o oprești, să o reiei sau să reglezi volumul.",
  },
  {
    question: "Pot asculta Radio Creștin pe telefon?",
    answer: (
      <>
        Da. Poți asculta direct în browser sau în aplicația Radio Creștin.
        Cu Apple CarPlay poți asculta și în mașină. Descarcă gratuit aplicația pentru{" "}
        <a
          href="https://play.google.com/store/apps/details?id=com.radiocrestin.radio_crestin"
          target="_blank"
          rel="noopener noreferrer"
        >
          Android (Google Play)
        </a>{" "}
        sau{" "}
        <a
          href="https://apps.apple.com/ro/app/radio-crestin/id6451270471"
          target="_blank"
          rel="noopener noreferrer"
        >
          iOS (App Store)
        </a>
        .
      </>
    ),
  },
  {
    question: "Cum recomand un post de radio nou?",
    answer: (
      <>
        Trimite-ne pe{" "}
        <a
          href="https://wa.me/40766338046?text=Buna%20ziua%20[radiocrestin.ro]%0A"
          target="_blank"
          rel="noopener noreferrer"
        >
          WhatsApp
        </a>{" "}
        numele postului, linkul către transmisie și o scurtă descriere.
        Vom analiza propunerea și îți vom răspunde.
      </>
    ),
  },
  {
    question: "Ce fac dacă un post de radio nu funcționează?",
    answer: (
      <>
        Dacă postul nu pornește sau se oprește des, reîncarcă pagina și verifică
        conexiunea la internet. Dacă problema persistă, scrie-ne pe{" "}
        <a
          href="https://wa.me/40766338046?text=Buna%20ziua%20[radiocrestin.ro]%0A"
          target="_blank"
          rel="noopener noreferrer"
        >
          WhatsApp
        </a>
        .
      </>
    ),
  },
  {
    question: "Pot asculta Radio Creștin în fundal?",
    answer:
      "Da. Poți asculta în timp ce folosești alte aplicații sau vizitezi alte site-uri. Pe telefon, redarea continuă și când blochezi ecranul.",
  },
  {
    question: "Cum aflu ce melodie se difuzează acum?",
    answer:
      "Vezi titlul melodiei și numele artistului în bara de redare, dacă postul transmite aceste informații.",
  },
];

function FAQContent() {
  return (
    <div className={styles.pageWrapper}>
      <header className={styles.header}>
        <a href="/" className={styles.logoLink}>
          <img
            src="/images/radiocrestin_logo.png"
            alt="Radio Creștin"
            width={40}
            height={40}
          />
          <span>Radio Creștin</span>
        </a>
        <ThemeToggle />
      </header>

      <Announcements inContent className={styles.announcements} />

      <main className={styles.container}>
        <h1>Întrebări frecvente</h1>
        <p className={styles.intro}>
          Află cum asculți Radio Creștin și ce poți face dacă un post nu pornește.
        </p>

        <div className={styles.faqList}>
          {faqData.map((item, index) => (
            <div key={index} className={styles.faqItem}>
              <h2 className={styles.question}>{item.question}</h2>
              <p className={styles.answer}>{item.answer}</p>
            </div>
          ))}
        </div>

        <div className={styles.contact}>
          <h2>Nu ai găsit răspunsul?</h2>
          <p>
            Scrie-ne pe{" "}
            <a
              href="https://wa.me/40766338046?text=Buna%20ziua%20[radiocrestin.ro]%0A"
              target="_blank"
              rel="noopener noreferrer"
            >
              WhatsApp
            </a>
          </p>
        </div>
      </main>

      <DownloadAppBanner />
      <FooterLinks showStoreBadges={false} />
    </div>
  );
}

export default function FAQApp({ announcements }: { announcements?: IAnnouncementsSnapshot }) {
  return (
    <ContextProvider initialState={{ stations: [], favouriteStations: [] }}>
      <AnnouncementsProvider snapshot={announcements}>
        <FAQContent />
      </AnnouncementsProvider>
    </ContextProvider>
  );
}
