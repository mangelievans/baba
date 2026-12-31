(() => {
    const endpoint = document.body.dataset.mentionUsersUrl;
    const fields = document.querySelectorAll(".mention-field");

    fields.forEach((field, fieldIndex) => {
        const textarea = field.querySelector("textarea");
        const suggestions = field.querySelector(".mention-suggestions");
        if (!textarea || !suggestions || !endpoint) {
            return;
        }

        const listId = `mention-suggestions-${fieldIndex}`;
        let activeIndex = -1;
        let requestController;
        let debounceTimer;

        textarea.setAttribute("aria-autocomplete", "list");
        textarea.setAttribute("aria-controls", listId);
        textarea.setAttribute("aria-expanded", "false");
        suggestions.id = listId;

        function currentMention() {
            const cursor = textarea.selectionStart;
            const beforeCursor = textarea.value.slice(0, cursor);
            const match = /(^|[^\w@])@([A-Za-z0-9_.-]*)$/.exec(beforeCursor);
            if (!match) {
                return null;
            }
            return {
                query: match[2],
                start: cursor - match[2].length - 1,
                end: cursor
            };
        }

        function closeSuggestions() {
            suggestions.hidden = true;
            suggestions.replaceChildren();
            textarea.setAttribute("aria-expanded", "false");
            textarea.removeAttribute("aria-activedescendant");
            activeIndex = -1;
        }

        function showStatus(message) {
            suggestions.replaceChildren();
            const item = document.createElement("li");
            item.className = "mention-status";
            item.setAttribute("role", "presentation");
            item.textContent = message;
            suggestions.append(item);
            suggestions.hidden = false;
            textarea.setAttribute("aria-expanded", "true");
        }

        function renderUsers(users) {
            suggestions.replaceChildren();
            if (users.length === 0) {
                showStatus("No users found.");
                return;
            }

            users.forEach((user, index) => {
                const option = document.createElement("li");
                option.id = `${listId}-option-${index}`;
                option.setAttribute("role", "option");
                option.setAttribute("aria-selected", "false");

                const name = document.createElement("span");
                name.className = "mention-name";
                name.textContent = user.name;

                const username = document.createElement("span");
                username.className = "mention-username";
                username.textContent = `@${user.username}`;

                option.append(name, username);
                suggestions.append(option);
            });

            suggestions.hidden = false;
            textarea.setAttribute("aria-expanded", "true");
            activeIndex = -1;
        }

        function setActiveOption(nextIndex) {
            const options = suggestions.querySelectorAll('[role="option"]');
            if (options.length === 0) {
                return;
            }
            activeIndex = (nextIndex + options.length) % options.length;
            options.forEach((option, index) => {
                const isActive = index === activeIndex;
                option.setAttribute("aria-selected", String(isActive));
                if (isActive) {
                    textarea.setAttribute("aria-activedescendant", option.id);
                    option.scrollIntoView({ block: "nearest" });
                }
            });
        }

        function chooseUser(username) {
            const mention = currentMention();
            if (!mention) {
                closeSuggestions();
                return;
            }

            const suffix = textarea.value.slice(mention.end);
            const separator = suffix && !/^\s/.test(suffix) ? "" : " ";
            const insertion = `@${username}${separator}`;
            textarea.setRangeText(insertion, mention.start, mention.end, "end");
            textarea.focus();
            closeSuggestions();
            textarea.dispatchEvent(new Event("input", { bubbles: true }));
        }

        async function loadUsers(query) {
            requestController = new AbortController();
            try {
                const url = new URL(endpoint, window.location.origin);
                url.searchParams.set("q", query);
                const response = await fetch(url, { signal: requestController.signal });
                if (!response.ok) {
                    throw new Error(`User lookup failed (${response.status}).`);
                }
                const users = await response.json();
                renderUsers(users);
            } catch (error) {
                if (error.name === "AbortError") {
                    return;
                }
                showStatus("Could not load users. Please try again.");
            }
        }

        textarea.addEventListener("input", () => {
            window.clearTimeout(debounceTimer);
            if (requestController) {
                requestController.abort();
            }

            const mention = currentMention();
            if (!mention) {
                closeSuggestions();
                return;
            }

            debounceTimer = window.setTimeout(() => loadUsers(mention.query), 120);
        });

        textarea.addEventListener("keydown", event => {
            if (suggestions.hidden) {
                return;
            }
            const options = suggestions.querySelectorAll('[role="option"]');
            if (event.key === "ArrowDown" && options.length) {
                event.preventDefault();
                setActiveOption(activeIndex + 1);
            } else if (event.key === "ArrowUp" && options.length) {
                event.preventDefault();
                setActiveOption(activeIndex < 0 ? options.length - 1 : activeIndex - 1);
            } else if (event.key === "Enter" && activeIndex >= 0 && options[activeIndex]) {
                event.preventDefault();
                chooseUser(options[activeIndex].querySelector(".mention-username").textContent.slice(1));
            } else if (event.key === "Escape") {
                closeSuggestions();
            }
        });

        textarea.addEventListener("blur", closeSuggestions);

        suggestions.addEventListener("pointerdown", event => {
            event.preventDefault();
            const option = event.target.closest('[role="option"]');
            if (option) {
                chooseUser(option.querySelector(".mention-username").textContent.slice(1));
            }
        });

        document.addEventListener("pointerdown", event => {
            if (!field.contains(event.target)) {
                closeSuggestions();
            }
        });
    });
})();
