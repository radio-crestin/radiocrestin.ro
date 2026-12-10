import type { ReactNode } from "react";
import FooterLinks from "@/components/FooterLinks";
import NavMenu from "@/components/NavMenu";
import styles from "./form.module.scss";

/**
 * Every state of an agreement page (the form, thanks, a wrong link, a failed load): the homepage's rounded panel
 * holding only the nav, then a left-aligned page with its title and content, then the footer.
 */
export default function AgreementShell({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <>
      <div className={styles.root}>
        <header className={styles.panel}>
          <nav className={styles.nav}>
            <a href="/" className={styles.logo}>
              <img src="/images/radiocrestin_logo.png" alt="" width={40} height={40} />
              Radio Creștin
            </a>
            <NavMenu />
          </nav>
        </header>
        <main className={styles.page}>
          {title && <h1 className={styles.title}>{title}</h1>}
          {children}
        </main>
      </div>
      <FooterLinks />
    </>
  );
}
