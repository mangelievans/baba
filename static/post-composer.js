(() => {
    const maxFiles = 4;
    const maxFileSize = 20 * 1024 * 1024;
    const maxTotalSize = 28 * 1024 * 1024;
    const supportedExtensions = new Set([
        "png", "jpg", "jpeg", "webp", "gif", "mp4", "m4v", "mov", "webm"
    ]);

    document.querySelectorAll("[data-post-composer]").forEach((form) => {
        const textarea = form.querySelector("#content");
        const mediaInput = form.querySelector("[data-media-input]");
        const cameraInput = form.querySelector("[data-camera-input]");
        const gifInput = form.querySelector("[data-gif-input]");
        const cameraButton = form.querySelector("[data-camera-button]");
        const gifButton = form.querySelector("[data-gif-button]");
        const emojiButton = form.querySelector("[data-emoji-button]");
        const emojiPicker = form.querySelector(".emoji-picker");
        const preview = form.querySelector("[data-media-preview]");
        const status = form.querySelector("[data-composer-status]");
        const submitButton = form.querySelector("[data-post-submit]");

        if (!textarea || !mediaInput || !cameraInput || !gifInput ||
                !preview || !status || !submitButton) {
            return;
        }

        let selectedFiles = [];
        let previewUrls = [];
        const supportsFileTransfer = typeof DataTransfer !== "undefined";

        const showStatus = (message) => {
            status.textContent = message;
            status.hidden = !message;
        };

        const fileExtension = (file) =>
            file.name.split(".").pop().toLowerCase();

        const updateSubmitButton = () => {
            submitButton.disabled =
                !textarea.value.trim() && selectedFiles.length === 0;
        };

        const syncNativeInputs = () => {
            if (!supportsFileTransfer) {
                selectedFiles = [
                    ...mediaInput.files,
                    ...cameraInput.files,
                    ...gifInput.files
                ];
                return;
            }

            const transfer = new DataTransfer();
            selectedFiles.forEach((file) => transfer.items.add(file));
            mediaInput.files = transfer.files;
            cameraInput.value = "";
            gifInput.value = "";
        };

        const renderPreview = () => {
            previewUrls.forEach((url) => URL.revokeObjectURL(url));
            previewUrls = [];
            preview.replaceChildren();
            preview.hidden = selectedFiles.length === 0;

            selectedFiles.forEach((file, index) => {
                const item = document.createElement("div");
                item.className = "post-media-preview-item";
                const url = URL.createObjectURL(file);
                previewUrls.push(url);

                if (["mp4", "m4v", "mov", "webm"].includes(fileExtension(file))) {
                    const video = document.createElement("video");
                    video.src = url;
                    video.controls = true;
                    video.playsInline = true;
                    video.muted = true;
                    video.preload = "metadata";
                    item.append(video);
                } else {
                    const image = document.createElement("img");
                    image.src = url;
                    image.alt = file.name;
                    item.append(image);
                }

                const removeButton = document.createElement("button");
                removeButton.type = "button";
                removeButton.className = "post-media-remove";
                removeButton.setAttribute("aria-label", `Remove ${file.name}`);
                removeButton.textContent = "×";
                removeButton.addEventListener("click", () => {
                    if (!supportsFileTransfer) {
                        clearSelections();
                        showStatus("Selected attachments were cleared.");
                        return;
                    }
                    selectedFiles.splice(index, 1);
                    syncNativeInputs();
                    renderPreview();
                    updateSubmitButton();
                    if (selectedFiles.length) {
                        showStatus(
                            `${selectedFiles.length} attachment${selectedFiles.length === 1 ? "" : "s"} selected.`
                        );
                    } else {
                        showStatus("");
                    }
                });
                item.append(removeButton);
                preview.append(item);
            });
        };

        const clearSelections = () => {
            mediaInput.value = "";
            cameraInput.value = "";
            gifInput.value = "";
            selectedFiles = [];
            renderPreview();
            updateSubmitButton();
        };

        const addFiles = (input) => {
            const incoming = Array.from(input.files);
            if (incoming.length === 0) {
                return;
            }

            const invalidFile = incoming.find((file) =>
                !supportedExtensions.has(fileExtension(file)) ||
                file.size === 0 ||
                file.size > maxFileSize
            );
            if (invalidFile) {
                showStatus(
                    `${invalidFile.name} is unsupported or larger than 20 MB.`
                );
                if (!supportsFileTransfer) {
                    clearSelections();
                } else if (input !== mediaInput) {
                    input.value = "";
                }
                if (supportsFileTransfer) {
                    syncNativeInputs();
                }
                return;
            }

            if (selectedFiles.length + incoming.length > maxFiles) {
                showStatus("You can attach up to four photos or videos.");
                if (!supportsFileTransfer) {
                    clearSelections();
                } else if (input !== mediaInput) {
                    input.value = "";
                }
                if (supportsFileTransfer) {
                    syncNativeInputs();
                }
                return;
            }

            const totalSize = selectedFiles.reduce(
                (size, file) => size + file.size, 0
            ) + incoming.reduce((size, file) => size + file.size, 0);
            if (totalSize > maxTotalSize) {
                showStatus("Keep all attachments together under 28 MB.");
                if (!supportsFileTransfer) {
                    clearSelections();
                } else if (input !== mediaInput) {
                    input.value = "";
                }
                if (supportsFileTransfer) {
                    syncNativeInputs();
                }
                return;
            }

            selectedFiles.push(...incoming);
            syncNativeInputs();
            renderPreview();
            updateSubmitButton();
            showStatus(
                `${selectedFiles.length} attachment${selectedFiles.length === 1 ? "" : "s"} selected.`
            );
        };

        mediaInput.addEventListener("change", () => addFiles(mediaInput));
        cameraInput.addEventListener("change", () => addFiles(cameraInput));
        gifInput.addEventListener("change", () => addFiles(gifInput));
        textarea.addEventListener("input", updateSubmitButton);

        if (cameraButton) {
            cameraButton.addEventListener("click", () => cameraInput.click());
        }
        if (gifButton) {
            gifButton.addEventListener("click", () => gifInput.click());
        }

        if (emojiButton && emojiPicker) {
            const closeEmojiPicker = () => {
                emojiPicker.hidden = true;
                emojiButton.setAttribute("aria-expanded", "false");
            };

            emojiButton.addEventListener("click", () => {
                emojiPicker.hidden = !emojiPicker.hidden;
                emojiButton.setAttribute(
                    "aria-expanded",
                    String(!emojiPicker.hidden)
                );
            });

            emojiPicker.addEventListener("click", (event) => {
                const choice = event.target.closest("[data-emoji]");
                if (!choice) {
                    return;
                }
                textarea.setRangeText(
                    choice.dataset.emoji,
                    textarea.selectionStart,
                    textarea.selectionEnd,
                    "end"
                );
                textarea.focus();
                textarea.dispatchEvent(new Event("input", { bubbles: true }));
                closeEmojiPicker();
            });

            document.addEventListener("pointerdown", (event) => {
                if (!form.contains(event.target) ||
                        (!emojiPicker.contains(event.target) &&
                         event.target !== emojiButton &&
                         !emojiButton.contains(event.target))) {
                    closeEmojiPicker();
                }
            });

            emojiPicker.addEventListener("keydown", (event) => {
                if (event.key === "Escape") {
                    closeEmojiPicker();
                    emojiButton.focus();
                }
            });
        }

        form.addEventListener("submit", (event) => {
            if (!textarea.value.trim() && selectedFiles.length === 0) {
                event.preventDefault();
                showStatus("Write something or attach a photo or video to post.");
                textarea.focus();
                return;
            }
            submitButton.disabled = true;
            submitButton.textContent = "Posting…";
        });

        updateSubmitButton();
    });
})();
