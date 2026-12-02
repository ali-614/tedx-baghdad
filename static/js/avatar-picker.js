/*
 * Clickable profile photo (see apps/accounts/templates/accounts/_avatar_picker.html).
 *
 * When a photo is chosen: check its size, show a preview, then save the form.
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

    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      if (!file) return;

      error.textContent = "";
      if (maxBytes && file.size > maxBytes) {
        error.textContent = "This photo is too big. The limit is " + Math.round(maxBytes / 1048576) + " MB.";
        input.value = "";
        return;
      }

      var img = document.createElement("img");
      img.src = URL.createObjectURL(file);
      img.alt = "New photo";
      img.className = "avatar avatar-lg";
      preview.replaceChildren(img);

      picker.classList.add("is-saving");
      picker.querySelector(".avatar-picker-overlay").textContent = "Saving…";
      input.form.requestSubmit();
    });
  });
})();
