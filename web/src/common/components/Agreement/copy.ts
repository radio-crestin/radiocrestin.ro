// Textele paginilor /actualizare-radio/… (stații) și /actualizare-producator/… (producători de muzică).
// Ne adresăm reprezentantului: cu „dumneavoastră”. Placeholderele dintre acolade ({name}, {date}, {email},
// {max}) rămân neschimbate. KIND_COPY are ce diferă între o stație și un producător; restul e comun.
import type { FieldCopy } from "@/components/Contact/copyText";
import type { Kind, OwnerType } from "./fields";

export const PRIVACY_PATH = "/privacy-policy/";

export const KIND_COPY = {
  station: {
    termsPath: "/termeni-statii/",
    termsName: "Termenii pentru stații",
    eyebrow: "Datele stației",
    title: "Actualizați datele pentru {name}",
    intro:
      "{name} apare gratuit în Radio Creștin: pe site, în aplicațiile de telefon, pe TV și în mașină. " +
      "Vă rugăm să verificați datele stației, să completați ce lipsește și să bifați confirmările de la final. " +
      "Durează 2–3 minute.",
    declined: "Pe {date} ați cerut ca stația să nu mai apară în Radio Creștin.",
    removal: {
      ask: "Nu mai doriți ca {name} să apară în Radio Creștin?",
      askLink: "Cereți scoaterea stației",
      title: "Scoaterea stației din Radio Creștin",
      intro: "Spuneți-ne cine face cererea. Scoatem stația de pe site și din aplicații în cel mult 7 zile.",
      back: "Vreau să rămână stația, înapoi la date",
    },
    subject: { title: "Stația", hint: "Așa cum apare în Radio Creștin. Corectați ce nu este bine." },
    artworkCaption: "Sigla stației din aplicații. Pentru altă siglă, scrieți-ne la {email}.",
    ownerHint: "Cine deține stația și răspunde pentru ce difuzează.",
    representativeHint: "Persoana care răspunde în numele stației. Aici trimitem o copie a datelor.",
    fields: {
      name: { label: "Numele stației" },
      website: { label: "Site-ul stației", placeholder: "radio-exemplu.ro" },
      public_email: { label: "Emailul public al stației", placeholder: "contact@radio-exemplu.ro" },
      rights_info: {
        label: "Licențe pentru muzică",
        hint:
          "De exemplu: UCMR-ADA nr. …, CREDIDAM nr. …, UPFR nr. …, sau „difuzăm doar conținut propriu”. " +
          "Ne ajută să arătăm Apple că stația are drepturile necesare.",
      },
      decline_reason: { label: "De ce nu doriți să apară stația?", hint: "Ne ajută să înțelegem. Puteți lăsa gol." },
    } as Record<string, FieldCopy>,
    individualHint: "Stația nu aparține unei organizații.",
    submitDecline: "Cere scoaterea stației",
    successDecline:
      "Am primit cererea. Vom scoate {name} de pe site și din aplicații în cel mult 7 zile. V-am trimis o confirmare la {email}.",
    privacyBefore:
      "Folosim datele doar pentru afișarea stației, pentru confirmările de mai sus și pentru a le arăta platformelor " +
      "de aplicații (Apple, Google). Citiți ",
  },
  producer: {
    termsPath: "/termeni-producatori/",
    termsName: "Termenii pentru producători",
    eyebrow: "Muzică la cerere",
    title: "Melodiile {name} în Radio Creștin",
    intro:
      "Pregătim în Radio Creștin o secțiune de muzică creștină la cerere, pe site și în aplicații, și am vrea să " +
      "includem și melodiile dumneavoastră. Vă rugăm să completați datele, să ne spuneți unde găsim melodiile și să " +
      "bifați confirmările de la final. Durează 2–3 minute.",
    declined: "Pe {date} ne-ați spus că nu doriți ca melodiile să apară în Radio Creștin.",
    removal: {
      ask: "Nu doriți ca melodiile {name} să apară în Radio Creștin?",
      askLink: "Spuneți-ne aici",
      title: "Melodiile nu vor apărea în Radio Creștin",
      intro: "Spuneți-ne cine face cererea. Dacă unele melodii apar deja, le scoatem în cel mult 7 zile.",
      back: "M-am răzgândit, înapoi la date",
    },
    subject: { title: "Artistul sau producătorul", hint: "Numele sub care apar melodiile." },
    artworkCaption: "Imaginea din aplicații. Pentru alta, scrieți-ne la {email}.",
    ownerHint: "Cine deține drepturile asupra melodiilor și răspunde pentru ele.",
    representativeHint: "Persoana care răspunde în numele producătorului. Aici trimitem o copie a datelor.",
    fields: {
      name: { label: "Numele artistului, formației sau producătorului" },
      website: { label: "Site sau pagină", placeholder: "artist-exemplu.ro" },
      public_email: { label: "Email public", placeholder: "contact@artist-exemplu.ro" },
      catalogue: {
        label: "Unde găsim melodiile",
        hint:
          "Linkuri spre albume, un canal YouTube, un dosar cu fișiere sau o listă de melodii. Câte una pe rând. " +
          "Puteți scrie și „le trimit pe email”.",
      },
      rights_info: {
        label: "Drepturi și licențe",
        hint:
          "De exemplu: „toate melodiile sunt compoziții proprii” sau membru UCMR-ADA, CREDIDAM, UPFR. " +
          "Ne ajută să arătăm Apple că aveți drepturile necesare.",
      },
      decline_reason: { label: "De ce nu doriți?", hint: "Ne ajută să înțelegem. Puteți lăsa gol." },
    } as Record<string, FieldCopy>,
    individualHint: "Melodiile nu aparțin unei organizații.",
    submitDecline: "Trimite răspunsul",
    successDecline:
      "Am primit răspunsul. Nu vom folosi melodiile {name}, iar pe cele care apar deja le scoatem în cel mult 7 zile. " +
      "V-am trimis o confirmare la {email}.",
    privacyBefore:
      "Folosim datele doar pentru afișarea melodiilor, pentru confirmările de mai sus și pentru a le arăta " +
      "platformelor de aplicații (Apple, Google). Citiți ",
  },
} satisfies Record<Kind, unknown>;

export const AGREEMENT_COPY = {
  answeredAccept: "Ultima actualizare: {date}. Puteți schimba datele oricând de aici.",
  sections: {
    owner: { title: "Titularul" },
    representative: { title: "Reprezentantul" },
    decline: { title: "Motivul", hint: "" },
    confirm: { title: "Confirmare", hint: "Ultimul pas. Detaliile sunt în {terms}." },
  },
  fields: {
    stream_urls: {
      label: "Adresele fluxului audio",
      hint: "Câte una pe rând. Le-am completat cu ce redăm acum.",
    },
    owner_type: {
      label: "Titularul este",
      options: {
        company: "O firmă",
        organization: "O asociație, fundație sau biserică",
        individual: "O persoană fizică",
      },
      optionHints: {
        company: "SRL, SA, PFA, II…",
        organization: "ONG, cult, parohie…",
      },
    },
    tax_id: { label: "CUI / CIF", placeholder: "RO12345678" },
    registration_number: {
      label: "Nr. de înregistrare",
      hint: "Registrul Comerțului sau Registrul asociațiilor și fundațiilor.",
    },
    country: { label: "Țara" },
    representative_name: { label: "Numele complet", placeholder: "Prenume și nume" },
    representative_role: { label: "Calitatea", placeholder: "Director, administrator, președinte…" },
    representative_email: { label: "Email", placeholder: "nume@exemplu.ro" },
    representative_phone: { label: "Telefon" },
    notes: { label: "Observații", hint: "Orice condiție sau precizare pentru noi. Puteți lăsa gol." },
  } as Record<string, FieldCopy>,
  ownerFields: {
    legal_name: {
      company: "Denumirea firmei",
      organization: "Denumirea organizației",
      individual: "Numele complet al titularului",
    },
    address: {
      company: "Adresa sediului",
      organization: "Adresa sediului",
      individual: "Adresa de domiciliu",
    },
  } as Record<string, Record<OwnerType, string>>,
  submit: { accept: "Salvează datele", sending: "Se trimite…" },
  afterSubmit: "Primiți o copie pe email. Puteți reveni oricând la acest link ca să actualizați datele.",
  privacy: { and: " și ", policy: "Politica de confidențialitate", after: "." },
  success: {
    title: "Vă mulțumim!",
    accept: "Am salvat datele pentru {name}. V-am trimis o copie la {email}.",
    change: "Modifică datele",
    home: "Mergi la Radio Creștin",
  },
  loading: "Se încarcă…",
  notFound: {
    title: "Linkul nu este valid",
    body: "Verificați că ați copiat tot linkul din email. Dacă tot nu merge, scrieți-ne la {email}.",
  },
  loadError: {
    title: "Nu am putut încărca formularul",
    retry: "Încearcă din nou",
  },
  banners: {
    invalid: "Vă rugăm să verificați câmpurile marcate cu roșu.",
    consents: "Vă rugăm să bifați confirmările de la final.",
    rate_limited: "Ați încercat de prea multe ori într-un timp scurt. Reveniți peste câteva minute.",
    not_found: "Linkul nu mai este valid. Scrieți-ne la {email} și vă trimitem altul.",
    network: "Nu am putut trimite. Verificați conexiunea la internet și încercați din nou.",
    server: "A apărut o problemă la noi. Vă rugăm să încercați din nou peste câteva minute.",
    too_large: "Textele sunt prea lungi. Scurtați observațiile și încercați din nou.",
  },
  errors: {
    required: "Vă rugăm să completați acest câmp.",
    too_long: "Vă rugăm să scrieți cel mult {max} caractere.",
    invalid_email: "Adresa de email nu pare corectă.",
    invalid_url: "Linkul nu pare corect, de exemplu: exemplu.ro",
    invalid_choice: "Vă rugăm să alegeți una dintre variante.",
    consent_required: "Bifați această confirmare.",
  } as Record<string, string>,
  contactEmail: "contact@radiocrestin.ro",
};

/** A field's label and hints for this kind: the kind's own wording first, then the shared one. */
export function fieldCopyFor(kind: Kind, name: string): FieldCopy {
  const shared = AGREEMENT_COPY.fields[name];
  const own = KIND_COPY[kind].fields[name];
  if (name === "owner_type" && shared) {
    return { ...shared, optionHints: { ...shared.optionHints, individual: KIND_COPY[kind].individualHint } };
  }
  return own ?? shared ?? { label: name };
}
