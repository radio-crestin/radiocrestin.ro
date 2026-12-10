// The agreement page (/actualizare-radio/<slug>/<code>/, /actualizare-producator/…): rendered on the Worker with
// the API's answer (`initial`), then hydrated with the same data, so it never waits for the API in the browser.
// A station owner's page (the API sends `stations`) gets OwnerForm; a producer, or an older API, SingleForm.
import { useEffect, useState } from "react";
import { fill } from "@/components/Contact/copyText";
import { CheckIcon } from "@/components/Contact/icons";
import { loadAgreement, type AgreementPage, type LoadResult } from "@/services/agreement";
import AgreementShell from "./AgreementShell";
import OwnerForm from "./OwnerForm";
import SingleForm from "./SingleForm";
import { AGREEMENT_COPY as COPY, KIND_COPY, OWNER_COPY } from "./copy";
import type { Decision } from "./fields";
import { isOwnerPage } from "./ownerFields";
import { ownerText, pageHeading, pageTitle, partyName } from "./pageCopy";
import { formatDate } from "./parts";
import styles from "./form.module.scss";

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
  /** The secret code from the URL; null when it has none (a wrong link). */
  code: string | null;
  /** What the API answered while the server rendered the page. */
  initial: LoadResult;
}

/** The page's last answer, over the form: when, and (once accepted) why the titular's fields are empty. */
function answeredText(page: AgreementPage): string | null {
  if (!page.answer) return null;
  const date = formatDate(page.answer.at);
  if (page.answer.decision === "accept") return fill(COPY.answeredAccept, { date });
  if (isOwnerPage(page)) return ownerText(page, OWNER_COPY.declined, { date });
  return fill(KIND_COPY[page.kind === "producer" ? "producer" : "station"].declined, { date });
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
      <AgreementShell>
        <p className={styles.status_line} role="status">
          {COPY.loading}
        </p>
      </AgreementShell>
    );
  }

  if (view.kind === "not_found" || view.kind === "load_error" || !page || !code) {
    const isMissing = view.kind !== "load_error";
    return (
      <AgreementShell title={isMissing ? COPY.notFound.title : COPY.loadError.title}>
        <p className={styles.lead}>
          {view.kind === "load_error" ? view.message : fill(COPY.notFound.body, { email: COPY.contactEmail })}
        </p>
        {!isMissing && code && (
          <button type="button" className={`${styles.btn} ${styles.btn_primary}`} onClick={retry}>
            {COPY.loadError.retry}
          </button>
        )}
      </AgreementShell>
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
      <AgreementShell title={pageHeading(page)}>
        <div className={styles.sections}>
          <div className={styles.card}>
            <div className={`${styles.card_body} ${styles.done}`} role="status">
              <span className={styles.done_icon} aria-hidden="true">
                <CheckIcon />
              </span>
              <h2>{COPY.success.title}</h2>
              <p>{body}</p>
              <div className={styles.actions}>
                <a href="/" className={`${styles.btn} ${styles.btn_primary}`}>
                  {COPY.success.home}
                </a>
                <button type="button" className={styles.btn} onClick={changeAgain}>
                  {COPY.success.change}
                </button>
              </div>
            </div>
          </div>
        </div>
      </AgreementShell>
    );
  }

  const answered = answeredText(page);
  const Form = isOwner ? OwnerForm : SingleForm;
  return (
    <AgreementShell title={pageHeading(page)}>
      {answered && <p className={styles.notice}>{answered}</p>}
      <Form key={formKey} code={code} page={page} onSent={onSent} />
    </AgreementShell>
  );
}
