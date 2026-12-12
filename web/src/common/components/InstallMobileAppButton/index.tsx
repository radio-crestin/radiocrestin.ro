import React from "react";

import styles from "./styles.module.scss";

export default function InstallMobileAppButton() {
  return (
      <div className={`${styles.mobileAppButtonContainer}`}>
        <p className={`${styles.mobileAppDescription}`}>
          Instalează aplicația Radio Creștin pe telefon.
        </p>
        <div className={`${styles.mobileAppLinkApps}`}>
          <a
              href="https://play.google.com/store/apps/details?id=com.radiocrestin.radio_crestin&pcampaignid=web_share&ref=website"
              target="_blank"
              rel="noopener noreferrer"
              className={`${styles.mobileAppButton}`}
          >
            <img src="./images/google-play-badge.svg" alt="Instalează Radio Creștin pe Android" className={`${styles.mobileAppButtonGooglePlay}`} />
          </a>

          <a
              href="https://apps.apple.com/ro/app/radio-crestin/id6451270471?l=ro&ref=website"
              target="_blank"
              rel="noopener noreferrer"
              className={`${styles.mobileAppButton}`}
          >
            <img src="./images/app-store-badge.svg" alt="Instalează Radio Creștin pe iOS" className={`${styles.mobileAppButtonGooglePlay}`} />
          </a>
        </div>

      </div>
  );
}
