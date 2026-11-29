// Rich text editor for every textarea.rich-text on the page. The HTML it
// produces is sanitised on the server before it is stored.
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("textarea.rich-text").forEach((textarea) => {
    const holder = document.createElement("div");
    holder.className = "editor";
    textarea.after(holder);
    textarea.hidden = true;
    const quill = new Quill(holder, {
      theme: "snow",
      modules: {
        toolbar: [
          [{ header: [2, 3, false] }],
          ["bold", "italic", "underline", "strike"],
          ["blockquote", "code-block", "link", "image"],
          [{ list: "ordered" }, { list: "bullet" }],
          ["clean"],
        ],
      },
    });
    if (textarea.value) quill.clipboard.dangerouslyPasteHTML(textarea.value);
    if (window.DjangoraMentions) window.DjangoraMentions.attachQuill(quill);
    textarea.form.addEventListener("submit", () => {
      const hasContent = quill.getText().trim() || quill.root.querySelector("img");
      textarea.value = hasContent ? quill.root.innerHTML : "";
    });
  });
});
