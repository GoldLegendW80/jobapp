// A31: the framed form's box takes the focus once its frame has loaded, as a page that focuses
// its first field does; the page then says where the focus is. With ?by=id or ?by=name, the
// frame's id or name is "body", which takes the document's `body` (named access).
const frame = document.querySelector("iframe, object");
const by = new URLSearchParams(location.search).get("by");
if (by === "id" || by === "name") frame.setAttribute(by, "body");
frame.addEventListener("load", () => {
  frame.contentDocument.getElementById("full-name").focus();
  document.getElementById("note").textContent =
    document.activeElement === frame ? "The form's box has the focus" : "The focus is elsewhere";
});
