/*
 * Clickable profile photo (see apps/accounts/templates/accounts/_avatar_picker.html).
 *
 * When a photo is chosen: check its size, show a preview, then save the form
 * (unless data-autosave="false": then it is only previewed).
 * The server checks the photo again; this file only makes it nicer to use.
 * No inline scripts: the Content-Security-Policy forbids them.
 */
(function () {
  "use strict";

  document.querySelectorAll("[data-avatar-picker]").forEach(function (picker) {
    var input = picker.querySelector('input[type="file"]');
    var preview = picker.querySelector("[data-avatar-preview]");
    var error = picker.querySelector("[data-avatar-error]");
    var maxBytes = parseInt(picker.dataset.maxBytes, 10) || 0;
    // Texts come from the template so they are translated (Arabic / English).
    var overlay = picker.querySelector(".avatar-picker-overlay");

    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      if (!file) return;

      error.textContent = "";
      if (maxBytes && file.size > maxBytes) {
        error.textContent = overlay.dataset.tooBigText;
        input.value = "";
        return;
      }

      var img = document.createElement("img");
      img.src = URL.createObjectURL(file);
      img.alt = "New photo";
      img.className = "avatar avatar-lg";
      preview.replaceChildren(img);

      // On the sign-up page the photo is sent together with the rest of the form.
      if (picker.dataset.autosave === "false") return;

      picker.classList.add("is-saving");
      overlay.textContent = overlay.dataset.savingText;
      input.form.requestSubmit();
    });
  });
})();
