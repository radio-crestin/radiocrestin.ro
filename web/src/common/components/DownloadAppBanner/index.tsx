import React, { useContext } from "react";
import { QRCodeSVG } from "qrcode.react";
import styles from "./styles.module.scss";
import { Context } from "@/context/ContextProvider";
import { SHARE_URL, APP_RATING, APP_REVIEW_COUNT } from "@/constants/constants";
import Star from "@/icons/Star";

export default function DownloadAppBanner() {
  const { ctx } = useContext(Context);
  const stationSlug = ctx?.selectedStation?.slug || "";
  const shareUrl = `${SHARE_URL}/${stationSlug}`;

  return (
    <div className={styles.download_app_banner}>
      <div className={styles.text_container}>
        <h2 className={styles.main_heading}>
          Descarcă aplicația Radio Creștin
        </h2>
        <p className={styles.sub_heading}>
          Ascultă toate posturile tale preferate într-un singur loc, gratuit și fără
          reclame.
        </p>
        <div className={styles.download_links_wrapper}>
          <div className={styles.link_container}>
            <div className={styles.link_box}>
              <a
                href="https://apps.apple.com/app/6451270471"
                target="_blank"
                rel="noopener noreferrer"
              >
                <img
                  loading="lazy"
                  src="/images/download_appstore_ro.svg"
                  alt="Descarcă Radio Creștin din App Store"
                  width={120}
                  height={40}
                />
              </a>
            </div>
            <div className={styles.link_box}>
              <a
                href="https://play.google.com/store/apps/details?id=com.radiocrestin.radio_crestin&hl=en_US"
                target="_blank"
                rel="noopener noreferrer"
              >
                <img
                  loading="lazy"
                  src="/images/download_playstore_ro.svg"
                  alt="Descarcă Radio Creștin din Google Play"
                  width={135}
                  height={40}
                />
              </a>
            </div>
          </div>
          {/* No star ratings anywhere while the API is in maintenance */}
          {!ctx?.maintenance && (
          <div className={styles.reviews_badge}>
            <span className={styles.stars}>
              {[1, 2, 3, 4, 5].map((i) => (
                <Star key={i} fillWidth={1} height={18} color="#FFD700" strokeColor="#DAA520" />
              ))}
            </span>
            <span className={styles.rating}>{APP_RATING.replace(".", ",")}</span>
            <span className={styles.review_count}>(peste {APP_REVIEW_COUNT} de recenzii)</span>
          </div>
          )}
        </div>
      </div>
      <div className={styles.image_container}>
        <img
          loading="lazy"
          className={styles.iphone13_mock_image}
          src="https://radio-crestin.s3.eu-central-1.amazonaws.com/media/public/iphone_desktop_size.png"
          alt="Aplicația Radio Creștin pe iPhone 13"
          width={300}
          height={600}
        />
        <img
          className={styles.iphone13_mobile_image}
          loading="lazy"
          src="https://radio-crestin.s3.eu-central-1.amazonaws.com/media/public/iphone_mob_size.png"
          alt="Aplicația Radio Creștin pe iPhone 13"
          width={200}
          height={400}
        />
      </div>
      <QRCodeSVG
        className={styles.qr_code}
        aria-label="Cod QR care deschide Radio Creștin pe telefon"
        value={shareUrl}
        size={90}
        level="M"
        bgColor="#f5f5f5"
        fgColor="#1a1a2e"
      />
    </div>
  );
}
