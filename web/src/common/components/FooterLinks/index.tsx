import styles from "./styles.module.scss";


interface FooterLinksProps {
  /** Pages that already render DownloadAppBanner above the footer hide the
   *  duplicate store badges. */
  showStoreBadges?: boolean;
}

export default function FooterLinks({ showStoreBadges = true }: FooterLinksProps) {
  // Read while rendering: a Worker's clock stands at 1970 outside a request (a page rendered on demand runs there).
  const year = new Date().getFullYear();
  return (
    <footer className={styles.footer}>
      <div className={styles.inner}>
        <div className={styles.top}>
          <div className={styles.brand}>
            <a href="/" className={styles.brand_logo}>
              <img
                src="/images/radiocrestin_logo.png"
                alt="Radio Creștin"
                width={36}
                height={36}
                loading="lazy"
              />
              <span>Radio Creștin</span>
            </a>
            <p className={styles.tagline}>
              Ascultă gratuit, la orice oră, muzică, predici și emisiuni
              de la posturi creștine din România și din diaspora.
            </p>
            {showStoreBadges && (
              <div className={styles.store_badges}>
                <a
                  href="https://apps.apple.com/app/6451270471"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  <img
                    loading="lazy"
                    src="/images/download_appstore_ro.svg"
                    alt="Descarcă din App Store"
                    width={120}
                    height={40}
                  />
                </a>
                <a
                  href="https://play.google.com/store/apps/details?id=com.radiocrestin.radio_crestin&hl=en_US"
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  <img
                    loading="lazy"
                    src="/images/download_playstore_ro.svg"
                    alt="Descarcă din Google Play"
                    width={135}
                    height={40}
                  />
                </a>
              </div>
            )}
          </div>

          <nav className={styles.columns} aria-label="Linkuri din subsol">
            <div className={styles.col}>
              <p className={styles.col_title}>Ascultă</p>
              <a href="/">Toate posturile</a>
              <a href="/muzica-crestina/">Muzică creștină</a>
              <a href="/predici/">Predici</a>
              <a href="/radio-crestin-pentru-copii/">Radio pentru copii</a>
            </div>
            <div className={styles.col}>
              <p className={styles.col_title}>Resurse</p>
              <a href="/descarca-aplicatia-radio-crestin/">Aplicația mobilă</a>
              <a href="/statistici/">Statistici</a>
              <a href="/intrebari-frecvente/">Întrebări frecvente</a>
              <a href="/church-hub/">Church Hub</a>
              <a href="/contact/">Contact</a>
            </div>
            <div className={styles.col}>
              <p className={styles.col_title}>Dezvoltatori</p>
              <a
                href="https://api.radiocrestin.ro/api/"
                target="_blank"
                rel="noopener noreferrer"
              >
                API
              </a>
              <a
                href="https://github.com/radio-crestin"
                target="_blank"
                rel="noopener noreferrer"
              >
                GitHub
              </a>
              <a
                href="https://www.figma.com/file/iXXR3dhUjwfDDZH4FlEZgx/radio_crestin_com"
                target="_blank"
                rel="noopener noreferrer"
              >
                Figma
              </a>
            </div>
            <div className={styles.col}>
              <p className={styles.col_title}>Legal</p>
              <a href="/privacy-policy/">Politica de confidențialitate</a>
              <a href="/terms-of-service/">Termeni și condiții</a>
              <a href="/termeni-statii/">Termeni pentru stații</a>
              <a href="/termeni-producatori/">Termeni pentru producători</a>
            </div>
          </nav>
        </div>

        <div className={styles.bottom}>
          <p>© {year} Radio Creștin. Toate drepturile rezervate.</p>
          <p>Făcut cu ♥ pentru ascultători.</p>
        </div>
      </div>
    </footer>
  );
}
