// Textele paginilor /actualizare-radio/… (stații) și /actualizare-producator/… (producători de muzică), după
// macheta aprobată (web/docs/design.md): pluralul politicos, diacritice corecte, fără semne de exclamare.
// Placeholderele dintre acolade ({name}, {date}, {email}, {max}, {count}, {station}) rămân neschimbate.
// KIND_COPY are ce diferă între o stație și un producător, OWNER_COPY pagina unui titular cu mai multe stații.
import { CONTACT_COPY } from "@/components/Contact/copy";
import type { FieldCopy } from "@/components/Contact/copyText";
import type { Kind, OwnerType } from "./fields";

export const PRIVACY_PATH = "/privacy-policy/";
export const OPTIONAL = "(opțional)";

export const KIND_COPY = {
  station: {
    termsPath: "/termeni-statii/",
    termsName: "Termenii pentru stații",
    title: "Actualizare date {name}",
    declined: "Pe {date}, ați cerut eliminarea stației din Radio Creștin.",
    removal: {
      ask: "Doriți să eliminați stația din Radio Creștin?",
      askLink: "Cereți eliminarea",
      title: "Cerere de eliminare a stației",
      intro: "Spuneți-ne cine trimite cererea. Vom elimina stația de pe site și din aplicații în cel mult 7 zile.",
    },
    subject: {
      title: "Datele stației",
      hint: "Verificați datele stației. Cele pe care nu le schimbați rămân neschimbate.",
    },
    ownerHint: "Persoana sau organizația care deține stația și răspunde pentru difuzarea ei.",
    representativeHint: "Persoana care completează formularul în numele titularului. Îi trimitem o copie a datelor.",
    fields: {
      name: { label: "Numele stației" },
      website: { label: "Site web", placeholder: "radio-exemplu.ro" },
      public_email: { label: "Adresa de e-mail publică", placeholder: "contact@radio-exemplu.ro" },
      rights_info: {
        label: "Drepturi și licențe",
        hint:
          "De exemplu: UCMR-ADA nr. …, CREDIDAM nr. …, UPFR nr. … sau „difuzăm doar conținut propriu”. Aceste " +
          "informații ne ajută să dovedim că titularul are drepturile necesare pentru difuzare.",
      },
    } as Record<string, FieldCopy>,
    submitDecline: "Trimiteți cererea",
    afterSubmit: "Vă trimitem o copie pe e-mail. Datele nu se schimbă pe site până când nu le verificăm.",
    successDecline:
      "Am primit cererea. Vom elimina stația {name} de pe site și din aplicații în cel mult 7 zile. " +
      "V-am trimis confirmarea la {email}.",
  },
  producer: {
    termsPath: "/termeni-producatori/",
    termsName: "Termenii pentru producători",
    title: "Actualizare date {name}",
    declined: "Pe {date}, ați cerut să nu includem melodiile în Radio Creștin.",
    removal: {
      ask: "Doriți să eliminați melodiile din Radio Creștin?",
      askLink: "Cereți eliminarea",
      title: "Cerere de eliminare a melodiilor",
      intro: "Spuneți-ne cine trimite cererea. Vom elimina melodiile deja disponibile în cel mult 7 zile.",
    },
    subject: {
      title: "Datele artistului",
      hint: "Numele sub care sunt cunoscute melodiile și unde le găsim.",
    },
    ownerHint: "Persoana sau organizația care deține drepturile asupra melodiilor.",
    representativeHint: "Persoana care completează formularul în numele producătorului. Îi trimitem o copie a datelor.",
    fields: {
      name: { label: "Numele artistului, al formației sau al producătorului" },
      website: { label: "Site web", placeholder: "artist-exemplu.ro" },
      public_email: { label: "Adresa de e-mail publică", placeholder: "contact@artist-exemplu.ro" },
      catalogue: {
        label: "Unde găsim melodiile",
        hint:
          "Adăugați adresele albumelor, ale unui canal YouTube sau ale unui dosar cu fișiere. Puteți scrie și " +
          "lista melodiilor, câte una pe rând, sau „vi le trimit pe e-mail”.",
      },
      rights_info: {
        label: "Drepturi și licențe",
        hint:
          "De exemplu: „melodiile sunt compoziții proprii” sau „avem licențe de la UCMR-ADA, CREDIDAM ori UPFR”. " +
          "Aceste informații ne ajută să dovedim că aveți drepturile necesare pentru melodii.",
      },
    } as Record<string, FieldCopy>,
    submitDecline: "Trimiteți răspunsul",
    afterSubmit: "Vă trimitem o copie pe e-mail. Datele se schimbă în aplicații după ce le verificăm.",
    successDecline:
      "Am primit răspunsul. Nu vom include melodiile {name}. Vom elimina melodiile deja disponibile în cel mult 7 zile. " +
      "V-am trimis confirmarea la {email}.",
  },
} satisfies Record<Kind, unknown>;

export const AGREEMENT_COPY = {
  answeredAccept:
    "Ați salvat datele pe {date}. Le puteți schimba oricând aici. Pentru confidențialitate, nu mai afișăm datele " +
    "titularului și ale reprezentantului: completați-le din nou când trimiteți formularul.",
  sections: {
    owner: {
      title: "Datele titularului",
      foot: "Aceste date nu vor fi publicate. Le folosim doar pentru acordul de difuzare.",
    },
    representative: { title: "Datele reprezentantului" },
    decline: { title: "Motivul cererii" },
    confirm: {
      title: "Confirmarea acordului",
      hint: "Păstrăm confirmarea împreună cu data și ora, ca dovadă a acordului.",
    },
  },
  fields: {
    phone: { label: "Telefon", placeholder: "0264 123 456" },
    whatsapp: { label: "WhatsApp", placeholder: "0712 345 678" },
    facebook: { label: "Facebook", placeholder: "facebook.com/radio-exemplu" },
    stream_url: { label: "Adresa fluxului live", placeholder: "https://stream.radio-exemplu.ro/live" },
    owner_type: {
      label: "Alegeți tipul titularului",
      options: {
        organization: "Asociație sau biserică",
        individual: "Persoană fizică",
        company: "Firmă",
      },
      optionHints: {
        organization: "ONG, cult sau parohie",
        individual: "Titularul este o persoană",
        company: "SRL, SA, PFA sau II",
      },
    },
    tax_id: { label: "Codul de identificare fiscală (CUI/CIF)", placeholder: "RO12345678" },
    registration_number: { label: "Numărul de înregistrare" },
    country: { label: "Țara", placeholder: "România" },
    representative_name: { label: "Numele și prenumele", placeholder: "Prenume și nume" },
    representative_role: { label: "Funcția", placeholder: "Director sau președinte" },
    representative_email: { label: "E-mail", placeholder: "nume@exemplu.ro" },
    representative_phone: { label: "Telefon" },
    decline_reason: { label: "Motivul cererii", hint: "Dacă doriți, spuneți-ne de ce cereți eliminarea." },
  } as Record<string, FieldCopy>,
  /** The titular's fields whose words follow its type. */
  byOwnerType: {
    legal_name: {
      organization: { label: "Numele organizației" },
      company: { label: "Numele firmei" },
      individual: { label: "Numele și prenumele titularului" },
    },
    address: {
      organization: { label: "Adresa sediului" },
      company: { label: "Adresa sediului" },
      individual: { label: "Adresa de domiciliu" },
    },
    registration_number: {
      organization: { label: "Numărul de înregistrare", placeholder: "Numărul din registrul asociațiilor" },
      company: { label: "Numărul de înregistrare", placeholder: "Numărul din Registrul Comerțului" },
      individual: { label: "Numărul de înregistrare" },
    },
    representative_role: {
      organization: { label: "Funcția", placeholder: "Director sau președinte" },
      company: { label: "Funcția", placeholder: "Director sau administrator" },
      individual: { label: "Funcția", placeholder: "De exemplu: titular sau împuternicit" },
    },
  } as Record<string, Record<OwnerType, FieldCopy>>,
  whatsappSame: "Același număr ca la telefon",
  removalBack: "Reveniți la formularul de actualizare a datelor",
  submit: { accept: "Salvați datele", sending: "Se trimit datele…" },
  privacy: { policy: "Politica de confidențialitate" },
  success: {
    title: "Vă mulțumim",
    accept:
      "Am primit datele pentru {name}. Le verificăm înainte să le afișăm pe site și în aplicații. " +
      "V-am trimis o copie la {email}.",
    change: "Schimbați datele",
    home: "Deschideți Radio Creștin",
  },
  loading: "Se încarcă…",
  notFound: {
    title: "Linkul nu este valid",
    body: "Verificați dacă ați copiat tot linkul din e-mail. Dacă problema continuă, scrieți-ne la {email}.",
  },
  loadError: {
    title: "Formularul nu s-a încărcat",
    retry: "Încercați din nou",
  },
  banners: {
    invalid: "Corectați câmpurile marcate cu roșu.",
    consents: "Bifați ambele căsuțe de confirmare de la final.",
    rate_limited: "Ați trimis formularul de prea multe ori într-un timp scurt. Încercați din nou peste câteva minute.",
    not_found: "Linkul nu mai este valid. Scrieți-ne la {email} pentru a primi un link nou.",
    network: "Nu am putut trimite formularul. Verificați conexiunea la internet și încercați din nou.",
    server: "A apărut o problemă. Încercați din nou peste câteva minute.",
    too_large: "Unele texte sunt prea lungi. Scurtați-le și încercați din nou.",
  },
  errors: {
    required: "Completați acest câmp.",
    too_long: "Scrieți cel mult {max} de caractere.",
    invalid_email: "Verificați adresa de e-mail.",
    invalid_url: "Verificați adresa. Exemplu: exemplu.ro",
    invalid_phone: "Verificați numărul de telefon. Exemplu: 0712 345 678",
    invalid_facebook: "Verificați adresa paginii de Facebook. Exemplu: facebook.com/radio-exemplu",
    invalid_stream_url: "Verificați adresa fluxului live. Exemplu: https://stream.radio-exemplu.ro/live",
    invalid_choice: "Alegeți una dintre variante.",
    consent_required: "Bifați această căsuță.",
    invalid_image: "Alegeți o imagine în format PNG, JPG sau WebP.",
    too_small: "Alegeți o imagine de cel puțin 200 × 200 pixeli.",
    too_large: "Imaginea depășește 10 MB. Alegeți un fișier mai mic.",
    // A station to add (the contact form's checks).
    need_website_or_listen_url: "Completați cel puțin site-ul web sau adresa fluxului live.",
    unsupported_image: "Nu putem folosi acest fișier. Alegeți o imagine în format PNG, JPG sau WebP.",
    file_too_large: "Imaginea depășește 10 MB. Alegeți un fișier mai mic.",
    image_too_large_dimensions: "Imaginea este prea mare. Alegeți una cu dimensiuni mai mici.",
    too_many_files: "Puteți adăuga o singură imagine.",
  } as Record<string, string>,
  contactEmail: "contact@radiocrestin.ro",
};

/** The stream address's play button and the check that runs 3 s after the typing stops. */
export const STREAM_COPY = {
  play: "Ascultați fluxul live",
  stop: "Opriți",
  status: {
    checking: "Verificăm adresa…",
    ok: "Fluxul live funcționează.",
    failed: "Nu am putut reda fluxul live. Verificați adresa.",
    insecure: "Adresa începe cu http:// și nu poate fi redată în această pagină. O vom verifica după ce salvați datele.",
    loading: "Se încarcă fluxul live…",
    playing: "Fluxul live se redă.",
  },
};

/** The logo (a station) or the picture (a producer): an inline row under the name, and its editor. */
export const ARTWORK_COPY = {
  station: {
    title: "Sigla stației",
    rule: "Pătrată, de cel puțin 512 pixeli.",
    statusPending: "Am primit sigla nouă. O verificăm înainte să o afișăm.",
    statusNew: "Sigla nouă se trimite odată cu formularul.",
    change: "Schimbați sigla",
    choose: "Alegeți sigla",
    discard: "Renunțați",
    discardLabel: "Renunțați la sigla nouă",
    viewLabel: "Vedeți sau încadrați sigla stației {name}",
    editorTitle: "Sigla stației {name}",
  },
  producer: {
    title: "Imaginea artistului",
    rule: "Pătrată, de cel puțin 512 pixeli.",
    statusPending: "Am primit imaginea nouă. O verificăm înainte să o afișăm.",
    statusNew: "Imaginea nouă se trimite odată cu formularul.",
    change: "Schimbați imaginea",
    choose: "Alegeți imaginea",
    discard: "Renunțați",
    discardLabel: "Renunțați la imaginea nouă",
    viewLabel: "Vedeți sau încadrați imaginea pentru {name}",
    editorTitle: "Imaginea pentru {name}",
  },
  editorHint: "Mutați imaginea în pătrat pentru a o încadra. În aplicații, colțurile siglei sunt rotunjite.",
  opening: "Se pregătește imaginea…",
  openFailed: "Nu am putut deschide imaginea. Încercați alt fișier.",
  canvasLabel: "Previzualizare. Mutați imaginea cu mouse-ul sau cu săgețile.",
  zoom: "Mărire",
  rotate: "Rotire",
  background: "Fundal:",
  backgrounds: { transparent: "Transparent", white: "Alb", black: "Negru" },
  cancel: "Anulați",
  use: "Folosiți imaginea",
  problems: {
    not_image: "Alegeți o imagine în format PNG, JPG sau WebP.",
    too_large: "Imaginea depășește 20 MB. Alegeți un fișier mai mic.",
    too_small: "Alegeți o imagine de cel puțin {min} × {min} pixeli.",
  },
};

/** A field's words for this kind: the kind's own first, then the shared ones. */
export function fieldCopyFor(kind: Kind, name: string): FieldCopy {
  return KIND_COPY[kind].fields[name] ?? AGREEMENT_COPY.fields[name] ?? { label: name };
}

/** A titular's or representative's field: some follow the titular's type (an organization's when none is chosen). */
export function legalFieldCopy(kind: Kind, name: string, ownerType: string): FieldCopy {
  const byType = AGREEMENT_COPY.byOwnerType[name];
  if (byType) return byType[(ownerType as OwnerType) || "organization"] ?? byType.organization;
  return fieldCopyFor(kind, name);
}

/** "o stație", "3 stații", "20 de stații": a number of stations, as Romanian says it. */
export function stationCount(count: number): string {
  if (count === 1) return "o stație";
  const lastTwo = count % 100;
  return count >= 20 && (lastTwo === 0 || lastTwo >= 20) ? `${count} de stații` : `${count} stații`;
}

/** One text for an owner with one station, another for several. */
export type ByCount = { one: string; many: string };
export const byCount = (texts: ByCount, count: number) => (count === 1 ? texts.one : texts.many);

/**
 * A station owner's page (one form for the owner and all its stations): what differs from a single station's.
 * Placeholders: {name} the owner's name, {station} its only station's name, {count} stationCount(…).
 */
export const OWNER_COPY = {
  title: "Actualizare date {name}",
  declined: {
    one: "Pe {date}, ați cerut eliminarea stației din Radio Creștin.",
    many: "Pe {date}, ați cerut eliminarea stațiilor din Radio Creștin.",
  },
  sections: {
    owner: {
      one: "Persoana sau organizația care deține stația și răspunde pentru difuzarea ei.",
      many: "Persoana sau organizația care deține stațiile și răspunde pentru difuzarea lor.",
    },
    contacts: {
      title: "Date de contact publice",
      hint: {
        one:
          "Ascultătorii vă pot scrie sau suna la aceste date. Le afișăm pe site și în aplicații dacă stația nu are " +
          "date de contact proprii.",
        many:
          "Ascultătorii vă pot scrie sau suna la aceste date. Le afișăm pentru stațiile fără date de contact proprii.",
      },
    },
    stations: {
      title: { one: "Datele stației", many: "Datele stațiilor" },
      hint: {
        one: "Verificați datele stației. Cele pe care nu le schimbați rămân neschimbate.",
        many: "Verificați datele fiecărei stații. Datele pe care nu le modificați rămân neschimbate.",
      },
    },
    representative: "Persoana care completează formularul în numele titularului. Îi trimitem o copie a datelor.",
  },
  contactFields: {
    public_email: { label: "Adresa de e-mail publică", placeholder: "contact@radio-exemplu.ro" },
    phone: { label: "Telefon", placeholder: "0264 123 456" },
    whatsapp: { label: "WhatsApp", placeholder: "0712 345 678" },
  } as Record<string, FieldCopy>,
  /** A station's own contacts: empty shows the owner's, in grey. */
  stationContacts: {
    fields: {
      public_email: { label: "Adresa de e-mail publică", placeholder: "Introduceți adresa de e-mail" },
      phone: { label: "Telefon", placeholder: "Introduceți numărul de telefon" },
      whatsapp: { label: "WhatsApp", placeholder: "Introduceți numărul de WhatsApp" },
    } as Record<string, FieldCopy>,
    hint: "Dacă lăsați un câmp gol, afișăm datele titularului, scrise cu gri.",
  },
  station: {
    remove: "Eliminați stația",
    removeLabel: "Eliminați stația {name}",
    removed: "Stația va fi scoasă din Radio Creștin după ce verificăm cererea.",
    undo: "Anulați eliminarea",
    undoLabel: "Anulați eliminarea stației {name}",
  },
  newStations: {
    add: "Adăugați o stație care nu este încă în Radio Creștin",
    tag: "Stație nouă",
    removeLabel: "Eliminați stația nouă {name}",
    full: "Puteți adăuga cel mult {max} stații într-un formular. Pentru a adăuga mai multe, scrieți-ne la {email}.",
  },
  removal: {
    ask: {
      one: "Doriți să eliminați stația din Radio Creștin?",
      many: "Doriți să eliminați toate stațiile din Radio Creștin?",
    },
    askLink: { one: "Cereți eliminarea", many: "Cereți eliminarea tuturor" },
    title: { one: "Cerere de eliminare a stației", many: "Cerere de eliminare a stațiilor" },
    intro: {
      one: "Spuneți-ne cine trimite cererea. Vom elimina stația de pe site și din aplicații în cel mult 7 zile.",
      many:
        "Spuneți-ne cine trimite cererea. Vom elimina toate cele {count} de pe site și din aplicații în cel mult 7 zile.",
    },
  },
  successDecline: {
    one:
      "Am primit cererea. Vom elimina stația {station} de pe site și din aplicații în cel mult 7 zile. " +
      "V-am trimis confirmarea la {email}.",
    many:
      "Am primit cererea. Vom elimina toate cele {count} de pe site și din aplicații în cel mult 7 zile. " +
      "V-am trimis confirmarea la {email}.",
  },
};

/** A station to add, on an owner's page: the contact form's new-station fields (NEW_STATION_SECTIONS). */
export const NEW_STATION_COPY: Record<string, FieldCopy> = {
  station_name: { label: "Numele stației", placeholder: "De exemplu, Radio Vocea Evangheliei" },
  website: { label: "Site web", placeholder: "radio-exemplu.ro" },
  listen_url: {
    label: "Adresa fluxului live",
    hint: "Puteți adăuga și pagina de pe care se ascultă stația. Completați cel puțin site-ul web sau adresa fluxului live.",
    placeholder: "https://stream.radio-exemplu.ro/live",
  },
  description: { label: "Descriere scurtă", hint: "Spuneți ce difuzează stația (muzică, predici, emisiuni) și de unde." },
  denomination: {
    label: "Cărei biserici sau confesiuni aparține stația?",
    placeholder: "Alegeți…",
    options: CONTACT_COPY.station.fields.denomination.options,
  },
  denomination_other: { label: "Care biserică sau confesiune?", placeholder: "Numele bisericii sau al confesiunii" },
  mission: {
    label: "Misiunea stației",
    hint: "De exemplu: vestirea Evangheliei, muzică de închinare, învățătură biblică sau slujirea unei biserici ori comunități locale.",
  },
  station_email: {
    label: "Adresa de e-mail a stației",
    hint: "Completați dacă este diferită de adresa de e-mail publică a titularului.",
  },
  facebook_url: { label: "Facebook", placeholder: "facebook.com/radio-exemplu" },
  note: { label: "Alte informații utile", hint: "Adăugați orice informație care ne ajută să includem stația." },
};
