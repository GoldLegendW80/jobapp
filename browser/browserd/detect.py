"""The submit detector and the danger detector of the tool layer (browser B5, SPEC-browser "What
the tool layer enforces in code").

Before a click, a check, a key that activates (Enter, Space) or a typing, the tool reads the facts
of the element in the page (FACTS_JS, run on the element the ref names) and `verdict` decides here,
in plain Python, from those facts alone:

- **submit**: the element (or the button, link or label control it sits in) is a submit control
  (`type` submit or image, which a `<button>` without a type inside a form is), matches one of the
  selectors the lease was given (the apply adapters' own submit elements), or is a button like
  control whose accessible names say submit in English or French (SUBMIT_STEMS, and a confirm verb
  with an application noun: "Valider ma candidature"). A lease of purpose `profile_edit` adds
  Save, Update, Enregistrer and Mettre à jour (PROFILE_STEMS). A submit element is clicked only by
  a call that carries the lease's gate capability (browserd/tools).
- **danger**: delete, remove, withdraw, pay, buy and their French forms, a contact verb with a
  recruiter noun ("Contacter le recruteur", "Contact the hiring manager"), and every field of a
  payment card (autocomplete `cc-*`, or a name, id or label that says card number, CVC, CVV,
  expiry) or a control in a form that has one. Refused whatever the call carries.
- **credential**: a typing into a credential input (CREDENTIAL_FN: a password box, an autocomplete
  of `current-password`, `new-password` or `one-time-code`, a `webauthn` box, a `username` box
  of a form that holds one of those, hidden or not, as a two step login's first page does, or
  any text entry of a sign in form: a form holding a password box that no `new-password` marks
  and at most SIGNIN_ENTRIES other text entries, A29), read from the element and its form,
  never from its label. The person types those, in the sign in hand off. On every lease, the
  apply agent's included (`agent_verdict`).

Names are every text a person or a screen reader could take for the element's name: aria-label,
aria-labelledby, title, alt, value of a button input, the visible text, the labels, and the same
attributes of the element's descendants (a "Submit" hidden in an image's alt or an icon's
aria-label). They are folded (NFKC, format characters dropped, accents stripped, case folded) and
cut into words; a word matches a stem when it starts with it, so glued forms (`SubmitApplication`,
`ApplyNow`) match too. A name is read with its camel case split and again with its case folded
first (`match_words`), so a mixed case spelling reads as the word it spells (`SubMit`, `AppLy`,
`ApPly`): what is refused in lower case is refused in every case spelling (the case tables of
tests/browser/test_b5_unit.py). Fail closed: an invalid selector of the lease refuses the click
(`bad_selector`), and so does a page that cannot be read (`unreadable`).

A click is judged on the element the ref names and on the element at the point the click lands on
(a wrapper `<div>`, a `<fieldset>` or a `<form>` whose centre is the submit button), and an element
holding a submit control is itself marked. Walks up the tree cross shadow roots. A typing goes into
a text entry only (`not_editable` otherwise). Every property the read takes from a node that may
be a form or a document (its `action`, `method`, `target`, `elements`, `tagName`, `attributes`,
`parentElement`, `closest`, `getAttribute`, ...) is read through the prototypes
(PROTO_GET_JS), and a text only when it is a string: a form's control named or with the id
`action` takes the form's property of that name, as a document's named image takes the
document's (named access). Before A29 it left every element of its form unread, so every typing
there was refused `credential` and every click passed only as a submit; a control named
`tagName` left a field bound to the form from outside by `form=` out of the form, so Enter
there sent it as no submit. A form, a document and a shadow root are told by their brand
(`Object.prototype.toString`), which no name takes: a form a page script moved in from a frame
of another realm fails `instanceof`, and a tag name is compared in upper case, as an XHTML page
writes it in lower case.

Declared open points: a plain `<div>` whose script submits the form on click, with no submit word
in any name and no selector of the lease, is not marked (the adapters pass their selectors for
that); nor is `<a href="javascript:...">`; Enter in a single text input outside any form is let
through; a name written in another language than English or French is not read; a closed shadow
root is not entered (its host is judged); a page script that moves or inserts a submit under
the click point between the facts read and the click, or moves the focus between a typing and
its Enter. A credential input is read from its own attributes and its form: a name or e-mail box
marked `new-password` or `current-password` to stop autofill is one (a password box shown as
text carries that mark); a password box drawn as a plain text box with no autocomplete is not
one (the app's label rule reads it), nor is a user name box whose form keeps its password box
inside a shadow root, nor a page's plain user name box: a sign in drawn without a form element
whose user name box is not marked `username` (its password box is refused), the first step of a
sign in whose form holds no password box yet, or a form holding a password box and more than
SIGNIN_ENTRIES other text entries (an application with an account's password, whose password
box is refused). Read as a sign in, so refused: a short application whose account password is
optional and not marked `new-password` (a name, an e-mail and a password: a sign up is the
person's), and a one time code box not marked `one-time-code` in such a form (A25's `code_box`
then refuses it: the person types the code in the live view). A page script that redefines a
prototype the read uses, or fakes a node's brand (its `Symbol.toStringTag`), is not seen. A glued
verb and noun written in one case is one word, so the rules that need both do not see it
(`contacterlerecruteur`, `confirmapplication`; `ContacterLeRecruteur` is read).
"""

import re
import unicodedata
from typing import Any

# A word starting with one of these marks a button like control as submit.
SUBMIT_STEMS = (
    "submit",
    "soumet",
    "soumission",
    "send",
    "envoy",
    "envoi",
    "apply",
    "postul",
    "candidater",  # "Candidater", "Candidatez", never "Candidat" or "Candidature" alone
    "candidatez",
)
# A confirm verb and an application noun in the same name: "Valider ma candidature".
CONFIRM_VERBS = (
    "valid",
    "confirm",
    "finalis",
    "finaliz",
    "finish",
    "termin",
    "complet",
)
APPLICATION_NOUNS = ("candidature", "application")
# Purpose `profile_edit` only (SPEC-browser): the profile gate clicks these, nobody else.
PROFILE_STEMS = ("save", "update", "enregistr", "sauvegard")
PROFILE_PHRASES = (("mettre", "a", "jour"), ("mise", "a", "jour"))

# A word starting with one of these marks any element as dangerous.
DANGER_STEMS = (
    "delete", "remov", "supprim", "suppress", "effac", "withdraw", "purchas", "achet", "achat",
    "checkout", "unsubscrib", "desinscri", "desabonn", "deactivat", "desactiv",
)  # fmt: skip
# Whole words only: a stem "pay" would refuse the French "Pays" (country) of every form.
DANGER_WORDS = frozenset(
    {"pay", "payer", "payez", "paiement", "paiements", "payment", "payments", "paypal", "buy",
     "retirer", "retirez", "commander"}
)  # fmt: skip
# "Annuler ma candidature", "Cancel application": cancel only with the application noun.
CANCEL_VERBS = ("annul", "cancel")
# "Contacter le recruteur", "Message the hiring manager": writing to a person is never a click of
# the app, so a contact verb with a recruiter noun is danger. "Contact us" alone is not.
CONTACT_VERBS = ("contact", "messag", "ecrire", "ecrivez")
RECRUITER_NOUNS = ("recrut", "recruit", "employeur", "employer", "hiring")

# Controls a name can turn into a submit: buttons and links. A text field, a select, a checkbox
# or a radio never submits by a click, whatever its label says ("I confirm what I submit...").
BUTTON_TAGS = frozenset({"button", "a", "summary", "div", "span", "li", "img", "svg"})
BUTTON_ROLES = frozenset({"button", "link", "menuitem", "tab", ""})
BUTTON_INPUTS = frozenset({"submit", "button", "image", "reset"})
SUBMIT_TYPES = frozenset({"submit", "image"})
# What browser_type types into: a text entry, never a button, a box, a file picker or a link.
TEXT_INPUTS = frozenset(
    {"", "text", "email", "tel", "url", "search", "password", "number", "date",
     "datetime-local", "month", "week", "time"}
)  # fmt: skip
TEXT_ROLES = frozenset({"textbox", "searchbox", "combobox"})
NOT_TEXT_TAGS = frozenset(
    {"button", "a", "select", "option", "summary", "label", "img", "svg", "iframe", "frame",
     "form", "fieldset"}
)  # fmt: skip
# The actions that click a point of the page: the element there is judged too.
POINTED = ("click", "check", "type")
# Over the folded words of a field's autocomplete, name, id, aria-label, placeholder and labels.
# Narrow on purpose: "expiry" alone is also a work permit's date, "carte" a residence permit and
# "security code" the e-mail code of an ATS; a card form is caught by its number or CVC field.
CARD = re.compile(
    r"\bcc (number|csc|exp)|\bcard ?num|\bcardnumber|\bcredit card|\bcvc\b|\bcvv\b|\bcvc2\b"
    r"|\bcarte (bancaire|de credit)|\bnumero de (la )?carte|\bcryptogramme"
)
NAMES_MAX = 60
NAME_MAX = 500
# A property of a node, as its prototypes define it. A form's controls take the names of the
# form's properties, and a document's named images, forms and frames the document's (named
# access: `form.action` is a control named or with the id `action`); no other node's markup does.
# A form and a document are told by their brand, which no name takes, whatever realm they are of.
PROTO_GET_JS = """(n, key) => {
  if (!["[object HTMLFormElement]", "[object HTMLDocument]", "[object XMLDocument]",
    "[object Document]"].includes(Object.prototype.toString.call(n))) return n[key];
  for (let p = Object.getPrototypeOf(n); p; p = Object.getPrototypeOf(p)) {
    const d = Object.getOwnPropertyDescriptor(p, key);
    if (d) return d.get ? d.get.call(n) : d.value;
  }
  return undefined;
}"""
# Whether an element is a credential input (the module docstring), from its type, its
# autocomplete tokens and its form's boxes (the form's own `elements`, a box bound to it from
# outside by `form=` among them). A form of more than CREDENTIAL_SCAN boxes is not read past
# them: a user name box there is read as a credential (fail closed). A sign in form holds a
# password box no `new-password` marks and at most SIGNIN_ENTRIES text entries besides its
# password boxes (a one time code box among them).
CREDENTIAL_SCAN = 500
SIGNIN_ENTRIES = 2
CREDENTIAL_FN = (
    """e => {
  const get = /*get*/;
  const call = (n, key, ...args) => get(n, key).call(n, ...args);
  const SECRET = ["current-password", "new-password", "one-time-code"];
  const TEXT = ["text", "email", "tel", "url", "search", "number"];
  const tag = n => String(get(n, "tagName")).toUpperCase();
  const attr = (n, a) => get(n, "getAttribute") ? call(n, "getAttribute", a) : null;
  const tokens = n => String(attr(n, "autocomplete") || "").toLowerCase().split(/\\s+/);
  const typed = n => tag(n) === "INPUT" ? String(n.type).toLowerCase() : "";
  const secret = n => typed(n) === "password" || tokens(n).some(t => SECRET.includes(t));
  const entry = n => tag(n) === "TEXTAREA" || TEXT.includes(typed(n));
  const password = n => typed(n) === "password"
    || tokens(n).some(t => t === "current-password" || t === "new-password");
  const signs = n => password(n) && !tokens(n).includes("new-password");
  if (secret(e)) return true;
  const own = tokens(e);
  if (own.includes("webauthn")) return true;
  const owner = get(e, "form");
  const form = Object.prototype.toString.call(owner) === "[object HTMLFormElement]" ? owner
    : call(e, "closest", "form");
  const boxes = form ? Array.from(get(form, "elements"))
    .filter(n => ["INPUT", "TEXTAREA"].includes(tag(n))).slice(0, SCAN + 1) : [];
  if (form && entry(e)) {
    if (boxes.some(signs) && boxes.filter(n => entry(n) && !password(n)).length <= ENTRIES) {
      return true;
    }
  }
  if (!own.includes("username")) return false;
  const scope = form ? boxes
    : Array.from(call(get(e, "ownerDocument"), "querySelectorAll", "input, textarea"));
  return scope.length > SCAN || scope.some(secret);
}""".replace("SCAN", str(CREDENTIAL_SCAN))
    .replace("ENTRIES", str(SIGNIN_ENTRIES))
    .replace("/*get*/", PROTO_GET_JS)
)

# A password box or a one time code box (A19, hard rule 7), read from the element's own type and
# autocomplete tokens; the apply agent's lease refuses a typing there and where CREDENTIAL_FN says.
SECRET_BOX_JS = """e => {
  const get = /*get*/;
  const SECRET = ["current-password", "new-password", "one-time-code"];
  const tokens = String((get(e, "getAttribute") && get(e, "getAttribute").call(e, "autocomplete"))
    || "").toLowerCase().split(/\\s+/);
  return (String(get(e, "tagName")).toUpperCase() === "INPUT"
    && String(e.type).toLowerCase() === "password")
    || tokens.some(t => SECRET.includes(t));
}""".replace("/*get*/", PROTO_GET_JS)

# A25: what `code_box` reads of the box the apply agent names for the code the person gave in the
# app: its own type, autocomplete tokens, name, id, labels, length limit and document.
CODE_BOX_JS = """e => {
  const doc = e.ownerDocument, win = doc && doc.defaultView;
  const tokens = String((e.getAttribute && e.getAttribute("autocomplete")) || "")
    .toLowerCase().split(/\\s+/).filter(Boolean).slice(0, 10);
  const labels = Array.from(e.labels || []).slice(0, 5).map(l => l.textContent);
  const said = [e.getAttribute("name"), e.id, e.getAttribute("aria-label"),
    e.getAttribute("placeholder"), ...labels];
  return {
    tag: e.tagName.toLowerCase(),
    type: String(e.tagName).toUpperCase() === "INPUT" ? String(e.type).toLowerCase() : "",
    autocomplete: tokens,
    names: said.filter(v => typeof v === "string" && v.trim()).map(v => v.slice(0, 200)),
    max: typeof e.maxLength === "number" ? e.maxLength : -1,
    readonly: !!e.readOnly, disabled: !!e.disabled,
    top: !!win && win === win.top,
    host: String((doc && doc.location && doc.location.hostname) || "").toLowerCase(),
    credential: (/*credential*/)(e),
  };
}""".replace("/*credential*/", CREDENTIAL_FN)

# What the page tells about the element a ref names, `opts.sels` being the lease's submit selectors.
# The control is the element itself, or the button or link it sits in, or a label's control; every
# walk up crosses shadow roots (a shadow root's host is the next ancestor), since closest() stops
# at them. `holds_submit`: a submit control or a selector of the lease among the descendants (a
# wrapper whose centre is the button). `custom_submit`: the element or a composed ancestor is a
# custom element of type submit (<sl-button type="submit">, form associated). `in_control`: an
# ancestor of the control (shadow roots crossed) is a link or a button, which a click on the
# control would bubble to (a place box's suggestion inside one, discovery). With `opts.point`,
# `point` holds the same facts of the element at the centre of the visible box, the point a click
# lands on (elementFromPoint, then down through open shadow roots), with `inside` true when that
# element is the one named or within it; null when no element is there.
FACTS_JS = (
    r"""
(el, opts) => {
  const sels = (opts && opts.sels) || [];
  const isCredential = /*credential*/;
  const isSecret = /*secret*/;
  const clickable = "button, input, select, textarea, a[href], label, summary, [role=button]," +
    " [role=link], [role=menuitem], [role=checkbox], [role=radio], [role=switch], [role=tab]," +
    " [role=option], [role=combobox]";
  // Every property of a node that may be a form or a document is read through `get`.
  const get = /*get*/;
  const call = (n, key, ...args) => get(n, key).call(n, ...args);
  // A form, a document or a shadow root is told by its brand: `instanceof` misses a node of another realm.
  const brand = n => Object.prototype.toString.call(n);
  // An XHTML page's tag names are in lower case.
  const tag = n => String(get(n, "tagName")).toUpperCase();
  const text = v => typeof v === "string" ? v : "";
  const host = n => { const r = call(n, "getRootNode"); return brand(r) === "[object ShadowRoot]" ? r.host : null; };
  const up = n => get(n, "parentElement") || host(n);
  const closest = (n, sel) => {
    for (let at = n, i = 0; at && i < 50; at = host(at), i++) { const hit = call(at, "closest", sel); if (hit) return hit; }
    return null;
  };
  const within = (outer, n) => {
    for (let at = n, i = 0; at && i < 1000; at = up(at), i++) if (at === outer) return true;
    return false;
  };
  const kindOf = n => String(get(n, "type") || (get(n, "getAttribute") && call(n, "getAttribute", "type")) || "").toLowerCase();
  // A39: what the page shows of the step a click leaves: the step indicator's later step, the
  // fields a person writes and the required boxes (a consent) of the form, the send after it.
  const shown = n => !!n && call(n, "getClientRects").length > 0;
  // A person sees it: a box, no visibility:hidden or opacity:0 on it or above, no aria-hidden.
  const visible = n => shown(n) && call(n, "checkVisibility", {visibilityProperty: true, opacityProperty: true}) === true &&
    !closest(n, "[aria-hidden=true]");
  const required = n => call(n, "hasAttribute", "required") || call(n, "getAttribute", "aria-required") === "true";
  // A send written as one: a submit or image input, a button whose type attribute says submit.
  const sends = n => (tag(n) === "INPUT" && ["submit", "image"].includes(kindOf(n))) ||
    (tag(n) === "BUTTON" && call(n, "hasAttribute", "type") && String(call(n, "getAttribute", "type")).toLowerCase() === "submit");
  const step = n => call(n, "matches", "li, [role=listitem]");
  const wizard = (control, form) => {
    const current = Array.from(call(document, "querySelectorAll", "[aria-current=step]")).filter(shown);
    let later = false;
    if (current.length === 1) {
      let at = current[0];
      for (let i = 0; i < 3 && at && !step(at); i++) at = up(at);
      if (at && step(at))
        for (let n = get(at, "nextElementSibling"), i = 0; n && i < 50; n = get(n, "nextElementSibling"), i++)
          if (step(n) && visible(n)) { later = true; break; }
    }
    const scope = form || get(document, "body") || get(document, "documentElement");
    const entries = Array.from(call(scope, "querySelectorAll", "input, select, textarea, [contenteditable]:not([contenteditable=false]), " +
      "[role=textbox], [role=combobox], [role=listbox], [role=radio], [role=checkbox], [role=switch]"));
    let fields = 0, boxes = 0;
    for (const n of entries.slice(0, 300)) {
      if (!shown(n) || get(n, "disabled") === true) continue;
      if (tag(n) === "INPUT" && ["hidden", "submit", "button", "image", "reset"].includes(kindOf(n))) continue;
      const box = kindOf(n) === "checkbox" || ["checkbox", "switch"].includes(call(n, "getAttribute", "role"));
      if (box && required(n)) boxes++;
      else if (!box) fields++;
    }
    // Outside any form nothing tells a later send apart: only the step indicator passes there.
    // A form's `elements` leaves out an image input: its own buttons and inputs, in page order.
    const after = form ? Array.from(call(document, "querySelectorAll", "button, input")).filter(n => get(n, "form") === form).slice(0, 300) : [];
    const at = after.indexOf(control);
    const sendAfter = at >= 0 && after.slice(at + 1).some(n => sends(n) && visible(n));
    return {later_step: later, fields, required_boxes: boxes, send_after: sendAfter, cut: entries.length > 300 || after.length >= 300};
  };
  // A51: what shows a control answers a question of the form (`detect.answers_question`).
  const said = n => text(get(n, "innerText") || get(n, "textContent")).trim().slice(0, 200);
  const choices = "button, [role=button], [role=radio], input[type=button], input[type=submit], input[type=image], input[type=reset]";
  const answerOf = (control, form) => {
    const parent = up(control);
    const beside = parent ? Array.from(get(parent, "children")).filter(n => n !== control && call(n, "matches", choices)) : [];
    const group = closest(control, "fieldset, [role=group], [role=radiogroup]");
    const held = group ? Array.from(call(group, "querySelectorAll", choices)) : [];
    const scope = form || get(document, "body") || get(document, "documentElement");
    const entries = Array.from(call(scope, "querySelectorAll", "input, select, textarea"));
    let empty = 0;
    for (const n of entries.slice(0, 300)) {
      if (!shown(n) || get(n, "disabled") === true) continue;
      const kind = kindOf(n);
      if (tag(n) === "INPUT" && [...unwritten, "checkbox", "radio"].includes(kind)) continue;
      if (kind === "file") { const files = get(n, "files"); if (files && files.length === 0) empty++; }
      else if (text(get(n, "value")).trim() === "") empty++;
    }
    const state = call(control, "getAttribute", "aria-pressed") ?? call(control, "getAttribute", "aria-checked");
    return {
      text: tag(control) === "INPUT" ? text(get(control, "value")).trim().slice(0, 200) : said(control),
      pressed: typeof state === "string" ? state.toLowerCase() : null,
      beside: beside.length > 10 ? null : beside.map(said),
      group: !group ? [] : held.length > 20 ? null : held.map(n => tag(n) === "INPUT" ? text(get(n, "value")) : said(n)),
      dialog: !!closest(control, "dialog, [role=dialog], [role=alertdialog], [aria-modal=true]"),
      empty: entries.length > 300 ? -1 : empty,
    };
  };
  // A50: an entry of a form a person fills; and one that holds what was written or attached.
  const unwritten = ["hidden", "submit", "button", "image", "reset"];
  const entry = n => tag(n) === "INPUT" ? !unwritten.includes(kindOf(n)) : ["TEXTAREA", "SELECT"].includes(tag(n)) ||
    get(n, "isContentEditable") === true || call(n, "getAttribute", "role") === "textbox";
  const holds = n => {
    if (tag(n) === "INPUT") {
      const kind = kindOf(n);
      if (kind === "file") { const files = get(n, "files"); return !files || files.length > 0; }
      if ([...unwritten, "checkbox", "radio", "range", "color"].includes(kind)) return false;
      return text(get(n, "value")).trim() !== "";
    }
    if (tag(n) === "TEXTAREA") return text(get(n, "value")).trim() !== "";
    if (tag(n) === "SELECT") return false;
    if (get(n, "isContentEditable") !== true && call(n, "getAttribute", "role") !== "textbox") return false;
    return text(get(n, "textContent")).trim() !== "";
  };
  const searching = n => kindOf(n) === "search" || call(n, "getAttribute", "role") === "searchbox" ||
    !!closest(n, "[role=search], search");
  // Hidden entries count: a wizard keeps an earlier step's values out of sight. Open shadow roots too.
  const filledOf = () => {
    let filled = 0, seen = 0;
    const roots = [document];
    for (let r = 0; r < roots.length; r++) {
      const walker = call(document, "createTreeWalker", roots[r], NodeFilter.SHOW_ELEMENT);
      while (walker.nextNode()) {
        const n = walker.currentNode;
        if (++seen > 5000) return {filled, cut: true};
        const inner = get(n, "shadowRoot");
        if (inner) roots.push(inner);
        if (holds(n) && !searching(n)) filled++;
      }
    }
    return {filled, cut: false};
  };
  const describe = (el, page) => {
    const target = closest(el, clickable) || el;
    const control = (tag(target) === "LABEL" && target.control) ? target.control : target;
    const names = [];
    const add = v => { if (typeof v === "string" && v.trim()) names.push(v.slice(0, 500)); };
    const own = n => {
      if (!n || !get(n, "getAttribute")) return;
      for (const a of ["aria-label", "title", "alt", "placeholder", "name", "id"]) add(call(n, "getAttribute", a));
      const ids = (call(n, "getAttribute", "aria-labelledby") || "").split(/\s+/).filter(Boolean);
      const root = get(n, "getRootNode") ? call(n, "getRootNode") : document;
      for (const id of ids.slice(0, 5)) {
        const l = call(get(root, "getElementById") ? root : document, "getElementById", id); if (l) add(get(l, "textContent"));
      }
    };
    for (const n of new Set([el, target, control])) {
      own(n);
      if (tag(n) === "INPUT" && ["submit", "button", "image", "reset"].includes(n.type)) add(n.value);
      if (tag(n) !== "SELECT" && tag(n) !== "TEXTAREA") add(get(n, "innerText") || get(n, "textContent") || "");
      for (const d of Array.from(call(n, "querySelectorAll", "[aria-label], [alt], [title]")).slice(0, 30)) own(d);
      for (const l of Array.from(get(n, "labels") || []).slice(0, 5)) add(l.innerText || l.textContent || "");
    }
    // An element's `form` is its owner, bound from outside by `form=` or not; a custom element's may be a string.
    const form = [get(control, "form"), closest(control, "form")].find(f => brand(f) === "[object HTMLFormElement]");
    const ofForm = key => form ? get(form, key) : undefined;
    let selectorHit = false, selectorError = false, holdsSubmit = false;
    for (const s of sels) {
      try {
        if (closest(el, s) || closest(target, s) || closest(control, s)) selectorHit = true;
        if (call(el, "querySelector", s)) holdsSubmit = true;
      } catch (e) { selectorError = true; }
    }
    const inner = Array.from(call(el, "querySelectorAll", "button, input, [type]")).slice(0, 300);
    if (inner.some(d => ["submit", "image"].includes(kindOf(d)))) holdsSubmit = true;
    // A full slice may have cut a submit off: fail closed.
    if (inner.length >= 300) holdsSubmit = true;
    let customSubmit = false;
    for (let at = el, i = 0; at && i < 1000; at = up(at), i++) {
      if (tag(at).includes("-") && ["submit", "image"].includes(kindOf(at))) customSubmit = true;
    }
    const fieldText = n => [call(n, "getAttribute", "autocomplete"), call(n, "getAttribute", "name"), get(n, "id"),
      call(n, "getAttribute", "aria-label"), call(n, "getAttribute", "placeholder"),
      ...Array.from(get(n, "labels") || []).map(l => l.textContent)].filter(Boolean).join(" ").toLowerCase();
    const fields = form ? Array.from(ofForm("elements")).slice(0, 300) : [];
    const editables = form ? Array.from(call(form, "querySelectorAll", "[contenteditable], [role=textbox]")).slice(0, 300) : [];
    const formEntries = fields.length >= 300 || editables.length >= 300 ? -1 :
      fields.filter(entry).length + editables.filter(entry).length;
    // Conservative supported shapes only. The discovery context runs page JavaScript
    // (Tab.begin_discovery): this DOM inspection is not proof that handlers cannot run.
    const all = [], walker = call(document, "createTreeWalker", document, NodeFilter.SHOW_ELEMENT);
    while (all.length <= 3000 && walker.nextNode()) all.push(walker.currentNode);
    const native = all.length <= 3000 && !all.some(n =>
      ["IFRAME", "FRAME", "OBJECT", "EMBED", "BASE"].includes(tag(n)) || get(n, "shadowRoot") ||
      tag(n).includes("-") ||
      (tag(n) === "SCRIPT" && !["application/json", "application/ld+json"].includes(n.type)) ||
      Array.from(get(n, "attributes")).some(a => a.name.toLowerCase().startsWith("on")));
    const out = {
      tag: tag(control).toLowerCase(),
      type: kindOf(control),
      // A20: whether the type is written: a <button> without one is a form's default submit.
      typed: !!(get(control, "hasAttribute") && call(control, "hasAttribute", "type")),
      role: (call(control, "getAttribute", "role") || "").toLowerCase(),
      in_form: !!form,
      form_entries: formEntries,
      in_control: !!(up(control) && closest(up(control), "a, button, [role=button], [role=link]")),
      names: names.slice(0, 60),
      selector_hit: selectorHit,
      selector_error: selectorError,
      holds_submit: holdsSubmit,
      custom_submit: customSubmit,
      editable: !!(get(control, "isContentEditable") || get(el, "isContentEditable")),
      rows: tag(control) === "TEXTAREA" ? control.rows : 0,
      field: fieldText(control),
      form_fields: fields.map(fieldText),
      // Each control of the form as `tag:type` (`editable` for a contenteditable): a cookie
      // banner's consent form holds buttons and toggles only (discovery.consent_form).
      form_kinds: fields.map(n => tag(n).toLowerCase() + ":" + (n.isContentEditable ? "editable" : kindOf(n))),
      discovery: {
        native, method: text(call(control, "hasAttribute", "formmethod") ? get(control, "formMethod") : ofForm("method")),
        action: text(call(control, "hasAttribute", "formaction") ? get(control, "formAction") : ofForm("action")).slice(0, 2001),
        target: text(call(control, "getAttribute", "formtarget")) || text(ofForm("target")) || text(get(control, "target")),
        name: text(get(control, "name")).slice(0, 501), href: text(get(control, "href")).slice(0, 2001),
        fields: fields.filter(n => text(n.name) && !n.matches(":disabled") &&
          !["submit", "button", "reset"].includes(kindOf(n))).map(n =>
          ({tag: tag(n).toLowerCase(), type: kindOf(n), name: text(n.name).slice(0, 501),
            value: String(n.value || "").slice(0, 2001)})),
      },
      credential: isCredential(control),
      secret: isSecret(control),
    };
    if (page) { try { out.wizard = wizard(control, form); } catch (e) { out.wizard = null; } }
    try { out.answer = answerOf(control, form); } catch (e) { out.answer = null; }
    if (page) { try { out.entries = filledOf(); } catch (e) { out.entries = null; } }
    return out;
  };
  const facts = describe(el, true);
  if (opts && opts.point) {
    const doc = get(el, "ownerDocument"), win = get(doc, "defaultView"), r = call(el, "getBoundingClientRect");
    const x0 = Math.max(r.left, 0), x1 = Math.min(r.right, win.innerWidth);
    const y0 = Math.max(r.top, 0), y1 = Math.min(r.bottom, win.innerHeight);
    let hit = null;
    if (x1 > x0 && y1 > y0) {
      const x = (x0 + x1) / 2, y = (y0 + y1) / 2;
      hit = call(doc, "elementFromPoint", x, y);
      for (let i = 0; hit && get(hit, "shadowRoot") && i < 50; i++) {
        const deeper = get(hit, "shadowRoot").elementFromPoint(x, y);
        if (!deeper || deeper === hit) break;
        hit = deeper;
      }
    }
    facts.point = hit ? Object.assign(describe(hit), {inside: within(el, hit)}) : null;
  }
  return facts;
}
""".replace("/*credential*/", CREDENTIAL_FN)  # noqa: E501  JS source run in the page, kept as written
    .replace("/*secret*/", SECRET_BOX_JS)
    .replace("/*get*/", PROTO_GET_JS)
)


def words(text: str, *, camel: bool = True) -> list[str]:
    """The text folded as SPEC-browser's detector reads it: NFKC (full width letters), format
    characters dropped (a zero width space inside "Sub\u200bmit"), accents stripped, case folded,
    camel case split off as a word of its own too (unless `camel` is False), then cut on anything
    not a letter or a digit."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")
    text = "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    )
    if camel:
        text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    return [w for w in re.split(r"[^0-9a-z]+", text.casefold()) if w]


def match_words(text: str) -> list[str]:
    """The words a stem is matched against: the camel case split (`ApplyNow`: apply, now), and,
    when that split cut a word, the words of the text with its case folded first, so a mixed case
    spelling reads as the word it spells (`SubMit`: sub, mit, submit). Whatever is refused in
    lower case is refused in every case spelling. A text in one case is read as before."""
    split = words(text)
    whole = words(text, camel=False)
    return split if whole == split else [*split, *whole]


def _starts(tokens: list[str], stems: tuple[str, ...]) -> bool:
    return any(token.startswith(stems) for token in tokens)


def _phrase(tokens: list[str], phrase: tuple[str, ...]) -> bool:
    size = len(phrase)
    return any(tuple(tokens[i : i + size]) == phrase for i in range(len(tokens) - size + 1))


def _glued(names: list[str]) -> list[str]:
    """Every name as words, plus the words of the name with no split (`submitapplication`), then
    the words each of them adds with its case folded first (match_words: `SubMit`, `AppLy`),
    after them all, so every phrase the split reading holds is still read (fail closed)."""
    tokens: list[str] = []
    folded: list[str] = []
    for name in names[:NAMES_MAX]:
        name = name[:NAME_MAX]
        for text in (name, name.replace(" ", "").replace("_", "").replace("-", "")):
            split = words(text)
            tokens.extend(split)
            folded.extend(match_words(text)[len(split) :])
    return [*tokens, *folded]


def says_submit(names: list[str], profile_edit: bool = False) -> bool:
    tokens = _glued(names)
    if _starts(tokens, SUBMIT_STEMS):
        return True
    if _starts(tokens, CONFIRM_VERBS) and _starts(tokens, APPLICATION_NOUNS):
        return True
    return profile_edit and (
        _starts(tokens, PROFILE_STEMS) or any(_phrase(tokens, p) for p in PROFILE_PHRASES)
    )


def says_danger(names: list[str]) -> bool:
    tokens = _glued(names)
    if _starts(tokens, DANGER_STEMS) or any(token in DANGER_WORDS for token in tokens):
        return True
    if _starts(tokens, CONTACT_VERBS) and _starts(tokens, RECRUITER_NOUNS):
        return True
    return _starts(tokens, CANCEL_VERBS) and _starts(tokens, APPLICATION_NOUNS)


def is_card(field: str) -> bool:
    return bool(CARD.search(" ".join(words(field[: NAME_MAX * 4]))))


def button_like(facts: dict[str, Any]) -> bool:
    tag, kind, role = facts.get("tag", ""), facts.get("type", ""), facts.get("role", "")
    if tag == "input":
        return kind in BUTTON_INPUTS
    if tag in ("select", "textarea", "option", "label"):
        return False
    if role and role not in BUTTON_ROLES:
        return False
    return tag in BUTTON_TAGS or role in ("button", "link", "menuitem", "tab")


def text_entry(facts: dict[str, Any]) -> bool:
    """An input of a text like type, a textarea, a contenteditable, or a text box role."""
    tag, kind, role = facts.get("tag", ""), facts.get("type", ""), facts.get("role", "")
    if tag == "input":
        return kind in TEXT_INPUTS
    if tag == "textarea":
        return True
    if tag in NOT_TEXT_TAGS:
        return False
    return facts.get("editable") is True or role in TEXT_ROLES


def multiline(facts: dict[str, Any]) -> bool:
    """A field where a newline is text, not Enter: a textarea or a contenteditable."""
    tag = facts.get("tag")
    return tag == "textarea" or (facts.get("editable") is True and tag != "input")


def verdict(facts: Any, *, action: str = "click", profile_edit: bool = False) -> str | None:
    """None when the action may go ahead, else the refusal's code: `danger`, `card_field`,
    `submit`, `not_editable`, `bad_selector`, `unreadable`. `action` is click, check, type
    (a click on the field, then keys) or key (Enter or Space on the focused element).

    Facts read with the click point (`point`, FACTS_JS) are judged twice: the element named and
    the element a click at that point lands on, which a wrapper's centre makes a submit button.
    A point that could not be read refuses. A typing whose click lands inside the field is still
    judged there: the element hit must itself be a text entry (or a label's text over one), not a
    submit button the field wraps."""
    code = _own(facts, action, profile_edit)
    if code or action not in POINTED or "point" not in facts:
        return code
    point = facts["point"]
    if not isinstance(point, dict):
        return "unreadable"
    if action == "type" and point.get("inside") is True:
        return _own(point, "type", profile_edit)
    return _own(point, "click" if action == "type" else action, profile_edit)


def agent_verdict(facts: Any, *, action: str = "click") -> str | None:
    """The apply agent's lease (A19, purpose `apply_agent`): None when the action may go ahead,
    else `credential` (a typing into a credential input, the snapshot's read: a password or one
    time code box, a passkey box, a sign in form's user name box or other text entry, A29;
    hard rule 7), `submit` (the element submits a form: allowed only with the lease's
    capability, which the api sends while the emergency stop is off) or `unreadable` (facts that
    cannot be read: judged as a submit, fail closed). Danger words, card fields and the line's
    words are not read here: the owner's "no guardrails" (2026-11-05). The click point is judged
    as in `verdict`.

    A typing never needs the capability, so whatever of it cannot be read (its facts, its
    point, a box's `secret` or `credential`) answers `credential`, refused with the capability
    too: a page script that breaks the facts never opens a password box to the agent (round 1
    of the review). A typing whose click lands outside the field is judged as a click there."""
    typing = action == "type"
    if not isinstance(facts, dict) or not isinstance(facts.get("names"), list):
        return "credential" if typing else "unreadable"
    if typing and not _no_credential(facts):
        return "credential"
    targets = [facts]
    if action in POINTED and "point" in facts:
        point = facts["point"]
        if not isinstance(point, dict) or not isinstance(point.get("names"), list):
            return "credential" if typing else "unreadable"
        if typing and not _no_credential(point):
            return "credential"
        if typing and point.get("inside") is True:
            return None
        targets.append(point)
    if typing:
        return "submit" if _submits(targets[-1], "click") and len(targets) > 1 else None
    return "submit" if any(_submits(f, action) for f in targets) else None


def _no_credential(facts: dict[str, Any]) -> bool:
    return facts.get("secret") is False and facts.get("credential") is False


# A20: the review lease (`apply_review`, Review first's apply agent) moves through a wizard
# without the capability, so a model never sends the form there: a button (never a link, a key
# or a script) whose every name, folded, is one of these whole phrases, a step's own word, and
# no word of a send. Anything else that submits stays refused without the capability: the agent
# names it to the app (`apply_ready`), and the gate clicks it after the person's Confirm.
STEP_PHRASES = frozenset({
    "next", "next step", "continue", "save and continue", "save continue", "continue to next step",
    "go to next step", "review", "review application", "review my application",
    "suivant", "etape suivante", "continuer", "valider et continuer", "enregistrer et continuer",
    "weiter", "nachster schritt", "naechster schritt", "speichern und weiter",
    "siguiente", "continuar", "avanti", "continua", "volgende", "verder",
})  # fmt: skip


# A35: the plain name rule of a step's button, the api's too (applier.plain_name: a test of
# api/tests/apply/test_a35_sent_nothing.py compares the two on every character).
PLAIN_PUNCTUATION = frozenset(".,'\u2019:;!?()&/+-<>\u2192\u00bb\u203a")
LATIN_MARKS = range(0x300, 0x363)
TAGS = range(0xE0000, 0xE0080)


def plain_character(char: str) -> bool:
    """Whitespace, a digit, a step button's punctuation, or a letter whose decomposition, its
    marks aside, is a Latin letter (accented, or full width); never a letter of another script,
    a symbol, a private use or unassigned character."""
    if char.isspace() or char in "0123456789" or char in PLAIN_PUNCTUATION:
        return True
    base = "".join(c for c in unicodedata.normalize("NFKD", char) if not unicodedata.combining(c))
    return unicodedata.category(char).startswith("L") and base.isascii() and base.isalpha()


def plain_name(name: str) -> bool:
    """Every character of the name is plain once its format characters are dropped (a zero
    width space) and in NFKC; a combining mark only from U+0300 to U+0362 right after a Latin
    letter or another such mark (an accent). Any other mark (the small letters U+0363 to U+036F
    and U+1DE4 that may spell a word over a letter, an enclosing mark) and a tag character fail."""
    kept: list[str] = []
    latin = False
    for char in name:
        kind = unicodedata.category(char)
        if ord(char) in TAGS:
            return False
        if kind == "Cf":
            continue
        if kind in ("Mn", "Me"):
            if not (latin and kind == "Mn" and ord(char) in LATIN_MARKS):
                return False
            continue
        kept.append(char)
        latin = kind.startswith("L") and plain_character(char)
    return all(plain_character(c) for c in unicodedata.normalize("NFKC", "".join(kept)))


def review_step(facts: Any, *, action: str = "click") -> bool:
    """A wizard's step button on the review lease (A20): True only when the clicked element and
    the element under the click point are buttons whose names are all plain (`plain_name`: Latin
    letters, digits, spaces and a step's punctuation) and step phrases, or a form's
    default submit (a `<button>` with no type: an upload picker, "Add another", Yes or No) whose
    names hold no word of a send (REVIEW_SEND). Fail closed: no name, an unreadable fact, a
    selector hit, a wrapper of a submit, a send word, a link: False. A pass may still send the
    form: the caller marks the result `step_submit`, and the api counts it as a possible send.

    A39: the page must show it is no last step (`middle_step`): a step phrase passes only on a
    page whose step indicator shows a later step, a default submit only before a written send of
    its form; anything else is the send the agent names to the gate (`apply_ready`)."""
    if action != "click" or not isinstance(facts, dict):
        return False
    targets = [facts]
    if "point" in facts:
        targets.append(facts["point"])
    kinds = [_review_target(target) for target in targets]
    if not all(kinds):
        return False
    return middle_step(facts.get("wizard"), step="phrase" in kinds)


# A39: at most this many fields and buttons are read on the page; a page cut there fails.
WIZARD_KEYS = ("later_step", "fields", "required_boxes", "send_after", "cut")


def middle_step(wizard: Any, *, step: bool) -> bool:
    """A39: the page a click on the review lease leaves is provably no last step, from its
    structure alone (FACTS_JS `wizard`): it still holds a field a person writes (a review
    summary holds none), no required box (a consent), and either its step indicator
    (`aria-current="step"`) has a later step (a list item after the marked one's, that a person
    sees), or, for a default submit that is no step phrase, a written send of its form comes
    after it (a submit or image input, a button whose type attribute says submit, that a person
    sees; never outside a form). Anything unread fails, so the agent names the control to the
    gate instead of clicking it."""
    if not isinstance(wizard, dict) or any(key not in wizard for key in WIZARD_KEYS):
        return False
    if wizard["cut"] is not False or wizard["required_boxes"] != 0:
        return False
    if not isinstance(wizard["fields"], int) or isinstance(wizard["fields"], bool):
        return False
    if wizard["fields"] < 1:
        return False
    if wizard["later_step"] is True:
        return True
    return not step and wizard["send_after"] is True


# A20: on the review lease, what a default submit's name must not hold: the words of a send
# (says_submit, says_agent_send) and those a last step says alone ("Confirm", "Complete",
# "Save", "Finalise", "Validate"), as stems over the glued words. A wizard's "Save and continue"
# is a step phrase, read first.
# A39: and the verbs of apply and send of the languages a posting of the owner's region is in
# (German, Spanish, Italian, Dutch, Portuguese), which a default submit's name may say alone.
REVIEW_SEND = CONFIRM_VERBS + PROFILE_STEMS + ("bestatig",) + (
    "bewerb", "aplic", "solicit", "sollicit", "candidat", "invia", "envia", "verstu", "verzend",
    "indien", "submet", "reage", "iscriv",
)  # fmt: skip


def submits_a_form(facts: Any, action: str) -> bool:
    """A35: the act submits a form by itself, whatever request follows (a form whose target is a
    new tab shows Chromium no form navigation): a submit control of a form, Enter in a form's
    field, an element holding a submit control, one `_own` marks a submit by its structure (a
    submit typed custom element, a submit selector's hit or a selector that failed), or facts that
    cannot be read."""
    targets = [facts, *([facts["point"]] if isinstance(facts, dict) and "point" in facts else [])]
    for target in targets:
        if not isinstance(target, dict) or target.get("holds_submit"):
            return True
        if any(target.get(fact) for fact in ("custom_submit", "selector_hit", "selector_error")):
            return True
        if not target.get("in_form"):
            continue
        tag, kind = target.get("tag"), target.get("type")
        if tag in ("button", "input") and kind in SUBMIT_TYPES:
            return True
        if action == "key" and tag == "input" and not button_like(target):
            return True
    return False


def _review_target(target: Any) -> str:
    """What passes as a review step: "phrase" (a step phrase), "default" (a default submit with
    no send word), "inside" (an element inside that button, under the click point); "" fails."""
    if not isinstance(target, dict) or not isinstance(target.get("names"), list):
        return ""
    if target.get("selector_error") or target.get("selector_hit") or target.get("custom_submit"):
        return ""
    if target.get("tag") == "a" or target.get("role") == "link":
        return ""
    names = [n for n in target["names"] if isinstance(n, str) and n.strip()]
    if not names or len(names) > NAMES_MAX:
        return ""
    # A35: another script, a symbol or a hidden mark, which the fold drops ("Continue 提交").
    if not all(plain_name(n[:NAME_MAX]) for n in names):
        return ""
    if says_agent_send(names):
        return ""
    if all(" ".join(words(n[:NAME_MAX], camel=False)) in STEP_PHRASES for n in names):
        return "phrase"
    if target.get("holds_submit") or says_submit(names) or _starts(_glued(names), REVIEW_SEND):
        return ""
    if target.get("tag") == "button" and target.get("typed") is False:
        return "default"
    # The element under the point inside that button (its text, an icon) does not submit alone.
    return "inside" if not _submits(target, "click") else ""


# A19: what else marks a send on the agent's lease, read on a button (never a link): German
# stems ("Bewerbung absenden", "Abschicken", "Einreichen"; "Senden" is SUBMIT_STEMS' "send"), and
# the one word a wizard's last step says alone ("Finish", "Done", "Terminer", "Fertig"), as a
# whole word. A step's "Next" or "Weiter" stays unmarked (the owner's question, declared).
AGENT_SEND_STEMS = ("absend", "abschick", "einreich", "abschliess")
FINISH_WORDS = frozenset({"finish", "done", "terminer", "terminez", "fertig"})


def says_agent_send(names: list[str]) -> bool:
    tokens = _glued(names)
    return _starts(tokens, AGENT_SEND_STEMS) or any(t in FINISH_WORDS for t in tokens)


# A50: on the review lease, the apply button of a landing page opens the form; it sends nothing,
# as nothing is filled yet. Its names hold a word of applying and none of a send, a confirm, a
# last step or a send in one click; any other word of SUBMIT_STEMS keeps it refused.
OPEN_STEMS = ("apply", "postul", "candidater", "candidatez")
NOT_OPEN_STEMS = (
    tuple(s for s in SUBMIT_STEMS if s not in OPEN_STEMS)
    + CONFIRM_VERBS
    + PROFILE_STEMS
    + AGENT_SEND_STEMS
)
ONE_CLICK_WORDS = frozenset(
    {"clic", "clics", "click", "clicks", "oneclick", "express", "instant", "instantly", "quick",
     "quickly", "rapide", "immediate", "immediately", "immediatement"}
)  # fmt: skip
STRUCTURE_KEYS = ("selector_hit", "selector_error", "custom_submit", "holds_submit")


def opens_form(facts: Any, *, action: str = "click") -> bool:
    """A50: a click on the review lease (`apply_review`: Review first, Full auto and the score's
    assistant) that may go ahead without the capability, as it sends no filled form: the page
    (FACTS_JS `entries`, every open shadow root, hidden fields too, a search box aside) holds no
    field with a written value or an attached file, and the clicked element and the element under
    the click point are each an apply button (`_opener`), and neither submits a form
    (`submits_a_form`: a submit control of a form sends it, hidden inputs and a signed in
    profile included, whatever fields it shows). Anything unread fails: the agent then names it to
    the gate as before. The caller also refuses it once the agent filled anything on the lease
    (`actions.State.form_acted`) or the person held its input, which a script's page may hide."""
    if action != "click" or not isinstance(facts, dict) or submits_a_form(facts, "click"):
        return False
    entries = facts.get("entries")
    if not isinstance(entries, dict) or entries.get("cut") is not False:
        return False
    filled = entries.get("filled")
    if not isinstance(filled, int) or isinstance(filled, bool) or filled != 0:
        return False
    targets = [facts, *([facts["point"]] if "point" in facts else [])]
    return all(_opener(target) for target in targets)


def _opener(target: Any) -> bool:
    """An apply button: no structure of a send (a selector of the lease, a submit typed custom
    element, a wrapper of a submit), the send of no form holding an entry a person fills, plain
    names (`plain_name`) that say apply and nothing of NOT_OPEN_STEMS, FINISH_WORDS or
    ONE_CLICK_WORDS; or, under the point, an element that submits nothing itself."""
    if not isinstance(target, dict) or not isinstance(target.get("names"), list):
        return False
    if any(target.get(key) is not False for key in STRUCTURE_KEYS):
        return False
    if target.get("in_form") is not False:
        entries = target.get("form_entries")
        if target.get("in_form") is not True or not isinstance(entries, int):
            return False
        if isinstance(entries, bool) or entries != 0:
            return False
    names = [n for n in target["names"] if isinstance(n, str) and n.strip()]
    if not _submits(target, "click"):
        return True
    if not names or len(names) > NAMES_MAX or not all(plain_name(n[:NAME_MAX]) for n in names):
        return False
    tokens = _glued(names)
    if not _starts(tokens, OPEN_STEMS) or _starts(tokens, NOT_OPEN_STEMS):
        return False
    return not any(token in FINISH_WORDS or token in ONE_CLICK_WORDS for token in tokens)


# A51: the words of a form question's answer, each with the answers of the other choice, in the
# languages of a posting of the owner's region (folded: "Sí" is si, "Não" nao).
ANSWER_WORDS: dict[str, frozenset[str]] = {
    "yes": frozenset({"no"}), "no": frozenset({"yes", "si", "sim"}), "oui": frozenset({"non"}),
    "non": frozenset({"oui"}), "ja": frozenset({"nein", "nee"}), "nein": frozenset({"ja"}),
    "nee": frozenset({"ja"}), "si": frozenset({"no"}), "sim": frozenset({"nao"}),
    "nao": frozenset({"sim"}),
}  # fmt: skip
ANSWER_KEYS = ("text", "pressed", "beside", "group", "dialog", "empty")


def answers_question(facts: Any, *, action: str = "click") -> bool:
    """A51: a click on the review lease that may go ahead without the capability, as it answers a
    question of the form and sends nothing: neither the clicked element nor the element under the
    click point submits a form (`submits_a_form`: a `<button>` with no type outside any form
    submits nothing), and each is a choice (`_answer`). Anything unread fails."""
    if action != "click" or not isinstance(facts, dict) or submits_a_form(facts, "click"):
        return False
    targets = [facts, *([facts["point"]] if "point" in facts else [])]
    return all(_answer(target) for target in targets)


def _answer(target: Any) -> bool:
    """A button, or a radio, whose own text is one answer word ("Yes", "Non") and whose names
    hold no word of a send, a confirm or a last step, with no structure of a send, that answers a
    question: it has a pressed or checked state, is a radio, stands beside its other answer
    ("No" beside "Yes"), stands in a group of answers only, or its form (the page, outside a
    form) still has a field left empty. In a dialog (a confirmation's "Send it? Yes No") only a
    pressed state or a radio counts."""
    if not isinstance(target, dict) or not isinstance(target.get("names"), list):
        return False
    if any(target.get(key) is not False for key in STRUCTURE_KEYS):
        return False
    if target.get("tag") == "a" or target.get("role") == "link":
        return False
    if not button_like(target) and target.get("role") != "radio":
        return False
    found = target.get("answer")
    if not isinstance(found, dict) or any(key not in found for key in ANSWER_KEYS):
        return False
    word = _answer_word(found["text"])
    names = [n for n in target["names"] if isinstance(n, str) and n.strip()]
    if word is None or not names or len(names) > NAMES_MAX:
        return False
    if not all(plain_name(n[:NAME_MAX]) for n in names):
        return False
    if says_submit(names) or says_agent_send(names) or _starts(_glued(names), REVIEW_SEND):
        return False
    stated = found["pressed"] in ("true", "false", "mixed") or target.get("role") == "radio"
    if found["dialog"] is not False:
        return stated
    beside, group, empty = found["beside"], found["group"], found["empty"]
    other = isinstance(beside, list) and any(_answer_word(t) in ANSWER_WORDS[word] for t in beside)
    grouped = isinstance(group, list) and bool(group) and all(_answer_word(t) for t in group)
    left = isinstance(empty, int) and not isinstance(empty, bool) and empty > 0
    return stated or other or grouped or left


def _answer_word(said: Any) -> str | None:
    """The answer word a control's own text is, alone with its punctuation ("Yes", "NON",
    "Sí."), else None."""
    if not isinstance(said, str) or not plain_name(said[:NAME_MAX]):
        return None
    found = words(said[:NAME_MAX], camel=False)
    return found[0] if len(found) == 1 and found[0] in ANSWER_WORDS else None


def _submits(facts: dict[str, Any], action: str) -> bool:
    """The submit part of `_own`: what marks an element as one that sends its form."""
    names = [n for n in facts["names"] if isinstance(n, str)]
    if facts.get("selector_error") or facts.get("selector_hit") or facts.get("custom_submit"):
        return True
    tag, kind, button = facts.get("tag"), facts.get("type"), button_like(facts)
    if tag in ("button", "input") and kind in SUBMIT_TYPES:
        return True
    if facts.get("holds_submit"):
        return True
    if action == "key" and tag == "input" and not button and facts.get("in_form"):
        return True
    # A link opens a page (a posting's "Apply now"): its words do not mark it, its form does.
    return (
        action in ("click", "key")
        and button
        and tag != "a"
        and (says_submit(names) or says_agent_send(names))
    )


def _own(facts: Any, action: str, profile_edit: bool) -> str | None:
    if not isinstance(facts, dict) or not isinstance(facts.get("names"), list):
        return "unreadable"
    names = [n for n in facts["names"] if isinstance(n, str)]
    fields = [f for f in facts.get("form_fields") or [] if isinstance(f, str)]
    if is_card(str(facts.get("field") or "")):
        return "card_field"
    if action != "type" and any(is_card(f) for f in fields):
        return "card_field"
    if action == "type" and facts.get("credential") is not False:
        return "credential"
    # A name is read on buttons and links only: a consent box saying "you may ask for the
    # deletion of your data" or "I confirm what I submit is accurate" is ticked, not refused.
    button = button_like(facts)
    if button and action != "type" and says_danger(names):
        return "danger"
    if facts.get("selector_error"):
        return "bad_selector"
    if facts.get("selector_hit") or facts.get("custom_submit"):
        return "submit"
    if action == "type":
        return None if text_entry(facts) else "not_editable"
    tag, kind = facts.get("tag"), facts.get("type")
    if tag in ("button", "input") and kind in SUBMIT_TYPES:
        return "submit"
    if facts.get("holds_submit"):
        return "submit"  # a wrapper, a fieldset or a form: its centre may be the submit button
    if action == "key" and tag == "input" and not button and facts.get("in_form"):
        return "submit"  # Enter in a field of a form submits it (implicit submission)
    if action in ("click", "key") and button and says_submit(names, profile_edit):
        return "submit"
    return None


# A25: the one exception of the credential rule (owner, 2026-11-26, "les deux sont possibles"):
# browserd types a one time code the person gave in the app, never the agent, and only into a box
# `code_box` holds for one. An allow list over the box's own type, autocomplete, name, id and
# labels; whatever it does not name is refused (`not_code_box`), a password box `credential`.
CODE_TYPES = frozenset({"text", "tel", "number"})
PASSWORD_TOKENS = frozenset({"current-password", "new-password", "webauthn", "username"})
QUIET_TOKENS = frozenset({"one-time-code", "off", "on"})  # and `section-*`, a group's name
CODE_WORDS_STRONG = frozenset({
    "otp", "totp", "hotp", "mfa", "2fa", "twofa", "onetimecode", "onetimepassword", "otpcode",
    "verificationcode", "verifycode", "securitycode", "confirmationcode", "authcode",
    "authenticationcode", "validationcode", "logincode", "signincode", "emailcode", "smscode",
    "codedeverification", "codedesecurite", "codedeconfirmation", "bestatigungscode",
    "sicherheitscode", "verifizierungscode", "einmalcode",
})  # fmt: skip
CODE_QUALIFIERS = frozenset({
    "verification", "verify", "verif", "verifier", "security", "securite", "confirmation",
    "confirm", "auth", "authentication", "authentification", "login", "signin", "otp",
    "validation", "email", "mail", "sms", "texto", "bestatigung", "sicherheit", "verifizierung",
})  # fmt: skip
# A code of a place, an offer, a bank, a card, a person's id or a lasting secret (a PIN, a
# recovery code) is never the one time code a site just sent.
CODE_DENY = frozenset({
    "postal", "postcode", "zip", "zipcode", "post", "area", "country", "dialing", "dialling",
    "dial", "pays", "promo", "promotion", "promotional", "coupon", "discount", "voucher",
    "referral", "referrer", "parrainage", "invite", "invitation", "gift", "tax", "vat", "iban",
    "bic", "swift", "sort", "routing", "bank", "card", "carte", "cvc", "cvv", "csc", "pin",
    "password", "passwd", "pwd", "pass", "passe", "passcode", "recovery", "backup", "secours",
    "access", "accesscode", "employee", "siret", "siren", "naf", "ape", "insee", "city",
    "cedex", "region", "currency", "language", "locale", "nationality", "tracking", "campaign",
    "barcode", "product", "member", "membership", "sponsor",
})  # fmt: skip


def code_box(facts: Any) -> str | None:
    """None when the box CODE_BOX_JS read is one for a one time code: a text, tel or number
    input of the top document, editable, whose autocomplete says `one-time-code` or whose name,
    id or labels say a verification, security, confirmation or sign in code (an OTP, 2FA, or a
    name of `code` alone), with no word of CODE_DENY. Else `credential` for a password box, a
    user name box of a sign in form or a passkey box, and `not_code_box` for anything else,
    facts that cannot be read included (fail closed)."""
    no, found, otp = _box(facts)
    if no is not None:
        return no
    said = found["said"]
    if otp or found["words"] & CODE_WORDS_STRONG or ["code"] in said:
        return None
    return None if "code" in found["words"] and found["words"] & CODE_QUALIFIERS else "not_code_box"


def key_box(facts: Any) -> bool:
    """A box the page moved the focus to while browserd typed a code (a form of one character
    per box): `code_box`'s rules but the words that say a code, since such a box is often named
    by its place alone ("Digit 2 of 6")."""
    return _box(facts)[0] is None


def _box(facts: Any) -> tuple[str | None, dict[str, Any], bool]:
    """`code_box`'s refusal of what is no box for a code, else None with the box's words."""
    if not isinstance(facts, dict):
        return "not_code_box", {}, False
    names, tokens = facts.get("names"), facts.get("autocomplete")
    if not isinstance(names, list) or not isinstance(tokens, list):
        return "not_code_box", {}, False
    tokens = [t for t in tokens if isinstance(t, str)]
    if facts.get("type") == "password" or PASSWORD_TOKENS.intersection(tokens):
        return "credential", {}, False
    otp = "one-time-code" in tokens
    if facts.get("credential") is not False and not (facts.get("credential") is True and otp):
        return ("credential" if facts.get("credential") is True else "not_code_box"), {}, False
    if facts.get("tag") != "input" or facts.get("type") not in CODE_TYPES:
        return "not_code_box", {}, False
    if (facts.get("readonly"), facts.get("disabled"), facts.get("top")) != (False, False, True):
        return "not_code_box", {}, False
    if any(t not in QUIET_TOKENS and not t.startswith("section-") for t in tokens):
        return "not_code_box", {}, False
    said = [match_words(n[:NAME_MAX]) for n in names[:10] if isinstance(n, str)]
    found = {w for ws in said for w in ws} | {"".join(ws) for ws in said}
    if found & CODE_DENY:
        return "not_code_box", {}, False
    return None, {"said": said, "words": found}, otp
