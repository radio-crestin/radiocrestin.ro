// The agreement page (/actualizare-radio/<slug>/<code>/, /actualizare-producator/…): rendered on the Worker with
// the API's answer (`initial`), then hydrated with the same data, so it never waits for the API in the browser.
// A station owner's page (the API sends `stations`) gets OwnerForm; a producer, or an older API, SingleForm.
import { useEffect, useState } from "react";
import ContactPage from "@/components/Contact/ContactPage";
import { fill } from "@/components/Contact/copyText";
import { CheckIcon, MusicIcon, RadioIcon } from "@/components/Contact/icons";
import contactStyles from "@/components/Contact/styles.module.scss";
import { loadAgreement, type AgreementPage, type LoadResult } from "@/services/agreement";
import OwnerForm from "./OwnerForm";
import SingleForm from "./SingleForm";
import { AGREEMENT_COPY as COPY, KIND_COPY, OWNER_COPY } from "./copy";
import type { Decision } from "./fields";
import { isOwnerPage } from "./ownerFields";
import { ownerText, pageHeading, pageTitle, partyName } from "./pageCopy";
import { formatDate } from "./parts";
import styles from "./styles.module.scss";

type View =
  | { kind: "loading" }
  | { kind: "not_found" }
  | { kind: "load_error"; message: string }
  | { kind: "form" }
  | { kind: "sent"; decision: Decision; email: string };

function viewFor(result: LoadResult): View {
  if (result.status === "ok") return { kind: "form" };
  if (result.status === "not_found") return { kind: "not_found" };
  return { kind: "load_error", message: fill(COPY.banners[result.status], { email: COPY.contactEmail }) };
}

interface Props {
  /** The secret code from the URL; null when it has none (the "Link nevalid" view). */
  code: string | null;
  /** What the API answered while the server rendered the page. */
  initial: LoadResult;
}

/** The page's heading over the form: what it is, whose it is, and its last answer. */
function FormHero({ page }: { page: AgreementPage }) {
  const kind = page.kind === "producer" ? "producer" : "station";
  const own = KIND_COPY[kind];
  const isOwner = isOwnerPage(page);
  const name = partyName(page);
  const answered =
    page.answer &&
    (page.answer.decision === "accept"
      ? COPY.answeredAccept
      : isOwner
        ? ownerText(page, OWNER_COPY.declined)
        : own.declined);
  return (
    <>
      <p className={contactStyles.eyebrow}>{isOwner ? ownerText(page, OWNER_COPY.eyebrow) : own.eyebrow}</p>
      <span className={contactStyles.header_icon} aria-hidden="true">
        {kind === "producer" ? <MusicIcon /> : <RadioIcon />}
      </span>
      <h1 className={contactStyles.hero_title}>{pageHeading(page)}</h1>
      <p className={contactStyles.hero_intro}>{isOwner ? ownerText(page, OWNER_COPY.intro) : fill(own.intro, { name })}</p>
      {answered && <p className={styles.answered}>{fill(answered, { date: formatDate(page.answer!.at) })}</p>}
    </>
  );
}

export default function AgreementForm({ code, initial }: Props) {
  const [page, setPage] = useState<AgreementPage | null>(initial.status === "ok" ? initial.page : null);
  const [view, setView] = useState<View>(() => viewFor(initial));
  // A new form from the page's data: after "Schimbați datele" or a reload.
  const [formKey, setFormKey] = useState(0);

  // The tab follows the page's name (the server sent the same title).
  useEffect(() => {
    if (page) document.title = pageTitle(page);
  }, [page]);

  async function retry() {
    if (!code) return;
    setView({ kind: "loading" });
    const result = await loadAgreement(code);
    if (result.status === "ok") {
      setPage(result.page);
      setFormKey((key) => key + 1);
    }
    setView(viewFor(result));
  }

  function onSent(sentPage: AgreementPage, decision: Decision, email: string) {
    setPage(sentPage);
    setView({ kind: "sent", decision, email });
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  function changeAgain() {
    setFormKey((key) => key + 1);
    setView({ kind: "form" });
  }

  if (view.kind === "loading") {
    return (
      <ContactPage
        analytics={false}
        hero={
          <p className={styles.loading} role="status">
            <span className={contactStyles.spinner} aria-hidden="true" /> {COPY.loading}
          </p>
        }
      />
    );
  }

  if (view.kind === "not_found" || view.kind === "load_error" || !page || !code) {
    const isMissing = view.kind !== "load_error";
    return (
      <ContactPage
        analytics={false}
        hero={
          <>
            <h1 className={contactStyles.hero_title}>{isMissing ? COPY.notFound.title : COPY.loadError.title}</h1>
            <p className={contactStyles.hero_intro}>
              {view.kind === "load_error" ? view.message : fill(COPY.notFound.body, { email: COPY.contactEmail })}
            </p>
            {!isMissing && code && (
              <button type="button" className={contactStyles.secondary_button} onClick={retry}>
                {COPY.loadError.retry}
              </button>
            )}
          </>
        }
      />
    );
  }

  const kind = page.kind === "producer" ? "producer" : "station";
  const isOwner = isOwnerPage(page);

  if (view.kind === "sent") {
    const name = partyName(page);
    const body =
      view.decision === "accept"
        ? fill(COPY.success.accept, { name, email: view.email })
        : isOwner
          ? ownerText(page, OWNER_COPY.successDecline, { email: view.email })
          : fill(KIND_COPY[kind].successDecline, { name, email: view.email });
    return (
      <ContactPage
        analytics={false}
        hero={
          <div className={contactStyles.success} role="status">
            <span className={contactStyles.success_icon}>
              <CheckIcon />
            </span>
            <h1 className={contactStyles.hero_title}>{COPY.success.title}</h1>
            <p className={contactStyles.hero_intro}>{body}</p>
            <div className={contactStyles.success_actions}>
              <button type="button" className={contactStyles.secondary_button} onClick={changeAgain}>
                {COPY.success.change}
              </button>
              <a href="/" className={contactStyles.submit}>
                {COPY.success.home}
              </a>
            </div>
          </div>
        }
      />
    );
  }

  const Form = isOwner ? OwnerForm : SingleForm;
  return (
    <ContactPage analytics={false} hero={<FormHero page={page} />}>
      <Form key={formKey} code={code} page={page} onSent={onSent} />
    </ContactPage>
  );
}
