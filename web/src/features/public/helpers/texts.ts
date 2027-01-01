/**
 * The words of /privacy, /terms and the public home page, in one module. Every sentence of the
 * privacy page is a named constant here, copied from tasks/mail/todo.md (M2) and tested against
 * the code by M21: a sentence changes with the code it describes, in the task that changes the
 * code, and `VERSION` changes with it. M4 records its own integer `CONSENT_VERSION`, not this date.
 *
 * Every figure is a constant of its own, interpolated once, so no number is typed twice.
 */

/** The version of the texts below. Bump it whenever a sentence of /privacy or /terms changes. */
export const VERSION = "2027-01-02";

/** The first sync searches this many days back (MAIL first sync, `newer_than:180d`). */
export const FIRST_SYNC_DAYS = 180;
/** The log of sends outlives a disconnect this many days (`MAIL_SENDS_KEEP_DAYS`). */
export const SENDS_KEEP_DAYS = 365;
/** Deleted mail leaves the server's backups within this many days (platform T10). */
export const BACKUP_DAYS = 7;
/** The storage ceiling per user (decision 14: `MAIL_STORAGE_MAX_MESSAGES`, `MAIL_STORAGE_MAX_BYTES`). */
export const STORAGE_MAX_MESSAGES = 20_000;
export const STORAGE_MAX_MEGABYTES = 300;
/** Which events were told is kept this many days (`TOLD_KEPT`, api/app/notifications/tick.py). */
export const TOLD_KEPT_DAYS = 30;

/**
 * Where the administrator is reached, set at build time with `VITE_CONTACT_EMAIL`. No address is
 * published until the owner has confirmed which one to show: unset or blank gives an empty string.
 * A function and not a constant, so that a test can stub the value.
 */
export function contactEmail(): string {
  const value: unknown = import.meta.env.VITE_CONTACT_EMAIL;
  return typeof value === "string" ? value.trim() : "";
}

/** The Contact section says this while no address is configured. */
export const NO_CONTACT = "No contact address is published yet.";

/**
 * The terms of the first sync's search. Gmail is asked for mail that contains one of the
 * keywords, or that comes from or goes to one of the systems, or to a company the user has a
 * posting for. M7's `query.py` builds the query from the same lists: the two must agree.
 */
export const SEARCH_KEYWORDS = [
  "application",
  "candidature",
  "interview",
  "entretien",
] as const;
export const SEARCH_SYSTEMS = [
  "ashbyhq.com",
  "greenhouse.io",
  "lever.co",
  "workday",
  "smartrecruiters",
  "teamtailor",
  "welcometothejungle",
] as const;
export const SEARCH_COMPANIES =
  "The websites of the companies you have a posting for in the app.";

export const WHAT_IS_READ =
  "The app looks at the sender, the recipients, the subject and the short preview of each new mail to decide whether it concerns one of your job postings. " +
  "It reads and stores the whole mail only when it does. " +
  `When you connect Gmail, it asks Gmail to search your last ${FIRST_SYNC_DAYS} days for the terms listed below. ` +
  "That search can also catch mail that is not about a job.";

/**
 * The job alert e-mails (SPEC-mail.md, "Job alert e-mails: a narrow exception", owner
 * 2026-10-30): read only for the providers ticked in Find jobs setup, from the addresses of
 * api/app/mail/alerts/providers.py, never their links.
 */
export const ALERT_EMAILS =
  "If you tick a job website's alert e-mails in Find jobs setup, the app also reads the whole alert e-mails that website sends you, only from its own sender addresses, to add the postings they list to your search. " +
  "It reads no other mail for this, never opens the links in them, and stores the postings, not the mails.";

export const WHERE_STORED = "This instance, on the owner's server.";

export const ASSISTANT =
  "Message content is sent to your own model provider only to match, label and draft, and only after you have given your consent; without it nothing of a mail is sent to a model. " +
  "Nothing is shared with anyone else.";

export const HOW_LONG =
  "Stored mail is kept until you disconnect or delete a thread, within a ceiling of " +
  `${STORAGE_MAX_MESSAGES.toLocaleString("en-US")} messages or ${STORAGE_MAX_MEGABYTES} MB of mail text, ` +
  `and it leaves the server's backups within ${BACKUP_DAYS} days.`;

export const AFTER_DISCONNECT =
  `After you disconnect, the app keeps for ${SENDS_KEEP_DAYS} days a log of the mails you sent through it, without any address or text, ` +
  "and keeps in the history of each posting the fact that its status changed because of a mail.";

export const DISABLED_ACCOUNT =
  "If the administrator disables your account, the app stops reading your mailbox and keeps what it stored until the account is enabled again or deleted.";

export const DELETE_ACCOUNT =
  "The app has no button to delete an account. " +
  "Write to the administrator at the address below: he deletes your account and everything in it, and the access is removed at Google.";

export const DISCONNECT =
  "To disconnect, open Account, find the Gmail card and choose Disconnect. " +
  "The app revokes its access at Google and deletes the mail it stored for you.";

export const LIMITED_USE =
  "The use of information received from Google APIs will adhere to the Google API Services User Data Policy, including the Limited Use requirements.";

export const GOOGLE_POLICY_URL =
  "https://developers.google.com/terms/api-services-user-data-policy";

/**
 * The app's browser (browser B11, SPEC-browser.md "Profiles and logins"): what it keeps, where,
 * the backups, how to forget, and the disk, said plainly.
 */
export const BROWSER_KEPT =
  "When you use the app's browser, it keeps a browser profile of your own, as a desktop browser does: the cookies, logins and site data of the sites you open in it, their history and their cache. " +
  "That is how you stay signed in from one session to the next. " +
  "The app also records the size of that profile and when it was last used.";

export const BROWSER_WHERE =
  "The profile is a folder on the owner's server, in a storage volume that only the browser service mounts. " +
  "That volume is not in the server's backups: losing it costs you your logins and nothing else.";

export const BROWSER_FORGET =
  "To forget, open Account, find Websites you are signed in to and choose Forget all logins: the folder is deleted and the sites ask you to sign in again. " +
  "Deleting your account deletes the folder too.";

export const BROWSER_DISK =
  "The server's disk is not encrypted: your profile is protected by a system user of its own with access for that user only (mode 0700), no other service mounts it, no backup holds it and it is deleted with your account, but the administrator of the server can read it.";

/** The notifications (api/app/notifications): what leaves the server, for whom, and how to stop. */
export const NOTIFICATIONS_SENT =
  "Notifications are off until you turn them on in a browser. " +
  "Each one then goes through the push service of that browser's maker (Google, Apple, Mozilla or Microsoft), encrypted for your browser alone: that service sees when one is sent to you, not what it says. " +
  "A notification can name a job title, a company or a website, and shows on your device as your settings there say.";

export const NOTIFICATIONS_KEPT =
  "The app keeps the address your browser gives for them, and each notification until it is delivered, for a day at most. " +
  `It also keeps for ${TOLD_KEPT_DAYS} days which events it told you about, without their text. What was waiting for you can stay in that list longer. ` +
  "To stop, open Account, find the Notifications card and turn them off; signing out stops them on that device too.";

/** /terms: a short plain statement. */
export const TERMS_PRIVATE =
  "jobapp is a private tool, open by invitation only.";
export const TERMS_WARRANTY =
  "It is provided as it is, with no warranty of any kind.";
export const TERMS_RESPONSIBILITY =
  "You are responsible for what you send through it.";

/** The public home page. */
export const HOME_INTRO =
  "jobapp is a private tool for your job search. It finds postings that fit your profile, writes a tailored CV and cover letter for each one, and applies for you when you say so.";
export const HOME_INVITE =
  "It is open by invitation only. If you have an account, sign in.";
