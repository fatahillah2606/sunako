// ========== Password manager ==========
let pwBlob;
let pwKey;
let allPasswords = [];
let selectedKeyFilters = [];
let visibleCount = 0;
let isObserving = false;
let animationTimeouts = [];
let isSelectionMode = false;
let selectedPasswordIds = [];
let recentActivePasswordId = null;

// Password list container
const pwList = document.getElementById("data_list");

// Filter chip
const filterChipSet = document.getElementById("filter-chip");

// Selection appbar
const selectionAppbar = document.getElementById("selection-appbar");
const selectionCount = selectionAppbar.querySelector("#select-count");

// Account info dialog
const accountInfoDialog = document.getElementById("account-info-dialog");
const accountInfoForm = document.getElementById("account_info");

// Open account info
async function openAccountInfo(pwId) {
    // Save the pwId to be used later
    recentActivePasswordId = pwId;

    // Get password/account info
    try {
        const reqData = {
            blob: pwBlob,
            key: pwKey,
        };

        const pwData = await sendRequest(
            "/api/encryptor/decrypt_link",
            reqData,
            "POST",
        );

        if (pwData.code === 200) {
            const pwDataJsonify = JSON.parse(pwData.data.content);
            const pwInfo = pwDataJsonify.find(
                (item) => item.password_id === pwId,
            );

            // Show the account credential into dialog
            accountInfoForm.url.value = pwInfo.url;
            accountInfoForm.name.value = pwInfo.name;
            accountInfoForm.username.value = pwInfo.username;
            accountInfoForm.password.value = pwInfo.password;
            accountInfoForm.note.value = pwInfo.note;

            await accountInfoDialog.show();
        }
    } catch (error) {
        if (error.code === 410) {
            showAlert(
                "Cannot decrypt password",
                "The password cannot be decrypted because the link has expired. Please ask the sender to send a new link.",
            );

            return;
        } else {
            showAlert(
                "Cannot decrypt password",
                "The sharing key is missing from the URL. Please double-check the link and try again.",
            );

            return;
        }
    }
}

// Close account info
async function closeAccountInfo() {
    accountInfoForm.reset();
    recentActivePasswordId = null;

    await accountInfoDialog.close();
}

// Save password option
const selectKeyDialog = document.getElementById("select-key-dialog");
const selectKeyForm = document.getElementById("select_key_form");
const confirmBtn = selectKeyDialog.querySelector(
    "div[slot='actions'] md-text-button:nth-child(2)",
);

async function openKeySelectorOption() {
    const available = await checkSession();
    if (available) {
        // Reset the internal return value state before showing
        selectKeyDialog.returnValue = "";

        // Clear any old radio selection / disable OK button
        selectKeyForm.reset();

        confirmBtn ? (confirmBtn.disabled = true) : "";

        await selectKeyDialog.show();

        return new Promise((resolve) => {
            selectKeyDialog.addEventListener(
                "closed",
                () => resolve(selectKeyDialog.returnValue),
                {
                    once: true,
                },
            );
        });
    } else {
        showAlert(
            "Cannot save passwords",
            "You need to login to save this password.",
        );
        return;
    }
}

function closeKeySelectorOption() {
    confirmBtn.disabled = true;
    selectKeyForm.reset();
}

// Save button handler on Account info dialog
accountInfoForm.save_btn.addEventListener("click", async (event) => {
    event.preventDefault();

    const available = await checkSession();
    if (available) {
        await accountInfoDialog.close();

        const confirmation = await openKeySelectorOption();
        if (confirmation === "confirm") {
            let accountInfo = new FormData(accountInfoForm);
            accountInfo = Object.fromEntries(accountInfo.entries());

            let keyForm = new FormData(selectKeyForm);
            keyForm = Object.fromEntries(keyForm.entries());

            const data = {
                passwords: [accountInfo],
                key: keyForm.key,
            };

            savePasswords(data);

            // clear the pwId
            recentActivePasswordId = null;
        } else {
            if (recentActivePasswordId) {
                openAccountInfo(recentActivePasswordId);
            }
        }
    } else {
        showAlert(
            "Unable to save password",
            "Your session has expired. Please log in again.",
        );
    }
});

// Save button handler for multiple selection option
async function saveSelected() {
    const confirmation = await openKeySelectorOption();
    if (confirmation === "confirm") {
        try {
            const reqData = {
                blob: pwBlob,
                key: pwKey,
            };

            const pwData = await sendRequest(
                "/api/encryptor/decrypt_link",
                reqData,
                "POST",
            );

            let accountInfo = [];

            if (pwData.code === 200) {
                const pwDataJsonify = JSON.parse(pwData.data.content);
                selectedPasswordIds.forEach((pwId) => {
                    accountInfo.push(
                        pwDataJsonify.find((item) => item.password_id === pwId),
                    );
                });

                let keyForm = new FormData(selectKeyForm);
                keyForm = Object.fromEntries(keyForm.entries());

                const data = {
                    passwords: accountInfo,
                    key: keyForm.key,
                };

                savePasswords(data);
            }
        } catch (error) {
            if (error.code === 410) {
                showAlert(
                    "Unable to save password",
                    "The password cannot be decrypted because the link has expired. Please ask the sender to send a new link.",
                );

                return;
            } else {
                showAlert(
                    "Unable to save password",
                    "The sharing key is missing from the URL. Please double-check the link and try again.",
                );

                return;
            }
        }
    }
}

// Save the password
function savePasswords(data) {
    const saveSharedAPI = "/api/user/password/save";
    sendRequest(saveSharedAPI, data, "POST")
        .then((response) => {
            deselectAll();
            showSnackbar(response.message);
        })
        .catch((error) => {
            showAlert("Failed to save password", error.message);
        });
}

// Handle the row click event manually
document.querySelectorAll(".dialog-radio-row").forEach((row) => {
    row.addEventListener("click", () => {
        const radio = row.querySelector("md-radio");
        if (radio && !radio.checked) {
            radio.checked = true;
            confirmBtn.disabled = false;

            // Dispatch change event manually so standard forms/listeners detect the change
            radio.dispatchEvent(new Event("change", { bubbles: true }));
        }
    });
});

// Load the passwords
function loadPasswords(passList, blob, key) {
    allPasswords = passList;
    pwBlob = blob;
    pwKey = key;

    renderPasswords();
    setupInfiniteScroll();
}

// Clears the list completely and renders from the beginning
function renderPasswords() {
    // Clear any pending staggered append timeouts from a previous filter run
    animationTimeouts.forEach((timeout) => clearTimeout(timeout));
    animationTimeouts = [];

    pwList.innerHTML = "";
    visibleCount = 0;

    // Render the initial block
    appendNextChunk(15);
}

// Helper function to update the visual state of a row instantly based on selection
function updateRowSelectionVisuals(pwId) {
    const itemWrapper = document.getElementById(`pw-row-${pwId}`);
    const menuContainer = document.getElementById(`menu-container-${pwId}`);

    if (!itemWrapper || !menuContainer) return;

    const isSelected = selectedPasswordIds.includes(pwId);

    if (isSelectionMode) {
        // Check if the checkbox already exists in the container
        let checkbox = document.getElementById(`checkbox-${pwId}`);

        if (!checkbox) {
            // Create it once if it doesn't exist
            menuContainer.innerHTML = `
                <md-checkbox 
                    id="checkbox-${pwId}" 
                    class="pointer-events-auto">
                </md-checkbox>
            `;
            checkbox = document.getElementById(`checkbox-${pwId}`);

            checkbox.onclick = (e) => {
                e.stopPropagation();
                togglePasswordSelection(pwId);
            };
        }

        // Animate the property change smoothly instead of rebuilding the DOM
        if (checkbox.checked !== isSelected) {
            checkbox.checked = isSelected;
        }

        // Apply M3 Selected State Colors
        if (isSelected) {
            itemWrapper.classList.remove("bg-md-surface-container");
            itemWrapper.classList.add("bg-md-secondary-container");

            // Switch icon style
            itemWrapper
                .querySelector("md-icon")
                .classList.add("material-icon-fill");

            // Switch text/icon color
            itemWrapper
                .querySelectorAll(".text-md-on-surface")
                .forEach((el) => {
                    el.classList.replace(
                        "text-md-on-surface",
                        "text-md-secondary",
                    );
                });
        } else {
            itemWrapper.classList.remove("bg-md-secondary-container");
            itemWrapper.classList.add("bg-md-surface-container");

            itemWrapper
                .querySelector("md-icon")
                .classList.remove("material-icon-fill");

            itemWrapper.querySelectorAll(".text-md-secondary").forEach((el) => {
                el.classList.replace("text-md-secondary", "text-md-on-surface");
            });
        }
    } else {
        // Restore default state
        itemWrapper.classList.remove("bg-md-secondary-container");
        itemWrapper.classList.add("bg-md-surface-container");

        itemWrapper
            .querySelector("md-icon")
            .classList.remove("material-icon-fill");

        itemWrapper.querySelectorAll(".text-md-secondary").forEach((el) => {
            el.classList.replace("text-md-secondary", "text-md-on-surface");
        });

        menuContainer.innerHTML = `
                <md-icon-button id="menu-${pwId}-anchor" class="text-md-on-surface-variant">
                    <md-icon>more_vert</md-icon>
                </md-icon-button>

                <md-menu id="menu-${pwId}-menu" anchor="menu-${pwId}-anchor">
                    <md-menu-item id="menu-${pwId}-select">
                        <div slot="headline">Select</div>
                    </md-menu-item>
                    <md-menu-item id="menu-${pwId}-save">
                        <div slot="headline">Save</div>
                    </md-menu-item>
                </md-menu>
            `;

        bindMenuEvents(pwId);
    }
}

// Helper to check selection states and update the App Bar UI
function syncSelectAllButtonState() {
    const filtered = getFilteredPasswords();

    // If no items are visible, don't try to sync
    if (filtered.length === 0) return;

    // Check if every single visible filtered item is in selection array
    const areAllFilteredSelected = filtered.every((pw) =>
        selectedPasswordIds.includes(pw.password_id),
    );

    // Target select-all button
    const selectAllButton = document.getElementById("select-all-btn");
    const selectAllMenu = document.getElementById("select-all-menu");

    if (!selectAllButton && !selectAllMenu) return;

    if (areAllFilteredSelected) {
        // Change button layout/text to Deselect All mode
        selectAllButton.title = "Deselect all";
        selectAllButton.querySelector("md-icon").innerHTML = "deselect";

        selectAllMenu.textContent = "Clear all";
    } else {
        // Fallback to standard Select All layout
        selectAllButton.title = "Select all";
        selectAllButton.querySelector("md-icon").innerHTML = "select_all";

        selectAllMenu.textContent = "Select all";
    }
}

// Function to toggle selection states
function togglePasswordSelection(pwId) {
    const index = selectedPasswordIds.indexOf(pwId);
    if (index > -1) {
        selectedPasswordIds.splice(index, 1);
    } else {
        selectedPasswordIds.push(pwId);
    }

    // If no items are left selected, exit selection mode automatically
    if (selectedPasswordIds.length === 0) {
        isSelectionMode = false;
        selectionAppbar.classList.add("hidden");

        // Refresh all elements currently inside the DOM list
        document.querySelectorAll('[id^="pw-row-"]').forEach((row) => {
            const id = parseInt(row.id.replace("pw-row-", ""));
            updateRowSelectionVisuals(id);
        });
    } else {
        selectionCount.textContent = selectedPasswordIds.length;
        updateRowSelectionVisuals(pwId);
    }

    syncSelectAllButtonState();
}

// Enter selection mode globally
function enterSelectionMode(initialPwId) {
    isSelectionMode = true;
    selectedPasswordIds = [initialPwId];
    selectionAppbar.classList.remove("hidden");
    selectionCount.textContent = selectedPasswordIds.length;

    // Switch every rendered item in the list into selection mode view state
    document.querySelectorAll('[id^="pw-row-"]').forEach((row) => {
        const id = parseInt(row.id.replace("pw-row-", ""));
        updateRowSelectionVisuals(id);
    });
}

// Helper to bind standard item menus
function bindMenuEvents(pwId) {
    const anchor = document.getElementById(`menu-${pwId}-anchor`);
    const menu = document.getElementById(`menu-${pwId}-menu`);

    if (!anchor || !menu) return;

    anchor.onclick = (e) => {
        e.stopPropagation();

        const isOpen = !menu.open;
        menu.open = isOpen;

        const row = document.getElementById(`pw-row-${pwId}`);
        if (row) {
            if (isOpen) {
                // Elevate the active row above all other list rows
                row.style.zIndex = "50";
            } else {
                // Reset z-index when closed
                row.style.zIndex = "";
            }
        }
    };

    menu.addEventListener("closed", () => {
        const row = document.getElementById(`pw-row-${pwId}`);
        if (row) row.style.zIndex = "";
    });

    // Select option
    document.getElementById(`menu-${pwId}-select`).onclick = (e) => {
        e.stopPropagation();
        menu.open = false;
        enterSelectionMode(pwId);
    };

    // Save option
    document.getElementById(`menu-${pwId}-save`).onclick = (e) => {
        e.stopPropagation();
        menu.open = false;

        enterSelectionMode(pwId);
        saveSelected();
    };
}

// Appends a specific number of elements sequentially with a timeout delay
function appendNextChunk(limit) {
    const filtered = getFilteredPasswords();
    const start = visibleCount;
    const end = Math.min(start + limit, filtered.length);

    if (start >= filtered.length) return;

    let localIndex = 0;

    for (let i = start; i < end; i++) {
        const pw = filtered[i];

        const itemWrapper = document.createElement("div");
        itemWrapper.id = `pw-row-${pw.password_id}`;

        // Material You curves
        let radiusClasses = "rounded-none";

        if (i === 0) {
            radiusClasses = "rounded-t-2xl rounded-b-md";
        } else if (i === filtered.length - 1) {
            radiusClasses = "rounded-b-2xl rounded-t-md";
        } else {
            radiusClasses = "rounded-md";
        }

        // Base classes + initial hidden transition state
        itemWrapper.className = `relative py-2.5 px-5 h-16 bg-md-surface-container ${radiusClasses} flex items-center justify-between gap-5 cursor-pointer transition-all duration-300 ease-out transition-showup-start`;

        itemWrapper.onclick = () => {
            if (isSelectionMode) {
                togglePasswordSelection(pw.password_id);
            } else {
                openAccountInfo(pw.password_id);
            }
        };

        itemWrapper.innerHTML = `
                <div class="flex items-center gap-5 pointer-events-none">
                    <md-icon class="text-md-on-surface">lock</md-icon>
                    <div>
                        <h2 class="md-typescale-title-medium text-md-on-surface font-bold! m-0">${pw.name}</h2>
                    </div>
                </div>

                <div id="menu-container-${pw.password_id}" class="relative flex items-center justify-center"></div>
                <md-ripple></md-ripple>
            `;

        // Append IMMEDIATELY to DOM in strict sequential order
        pwList.appendChild(itemWrapper);
        updateRowSelectionVisuals(pw.password_id);

        // Trigger transition stagger without delaying DOM insertion
        const delay = localIndex * 35;
        setTimeout(() => {
            itemWrapper.classList.remove("transition-showup-start");
            itemWrapper.classList.add("transition-showup-end");
        }, delay);

        localIndex++;
    }

    visibleCount = end;
}

function getFilteredPasswords() {
    let filtered = allPasswords;

    return filtered;
}

function setupInfiniteScroll() {
    if (isObserving) return;

    let sentinel = document.getElementById("scroll-sentinel");
    if (!sentinel) {
        sentinel = document.createElement("div");
        sentinel.id = "scroll-sentinel";
        sentinel.className = "h-1 w-full";
        pwList.after(sentinel);
    }

    const observer = new IntersectionObserver(
        (entries) => {
            if (entries[0].isIntersecting) {
                const filtered = getFilteredPasswords();
                // Only fetch next chunk if there are remaining items left out of the DOM
                if (visibleCount < filtered.length) {
                    appendNextChunk(10); // Append 10 more to the bottom without touching previous ones
                }
            }
        },
        { rootMargin: "100px" },
    );

    observer.observe(sentinel);
    isObserving = true;
}

// Select all passwords that match the current filter
function selectAllFiltered() {
    // Ensure selection mode is globally active
    isSelectionMode = true;

    // Get the current filtered subset
    const filtered = getFilteredPasswords();

    // Determine if ALL currently filtered passwords are already selected
    const areAllFilteredSelected = filtered.every((pw) =>
        selectedPasswordIds.includes(pw.password_id),
    );

    if (areAllFilteredSelected) {
        // If all filtered passwords are selected, deselect only these filtered ones
        const filteredIds = filtered.map((pw) => pw.password_id);
        selectedPasswordIds = selectedPasswordIds.filter(
            (id) => !filteredIds.includes(id),
        );

        // If this leaves the global list completely clear, exit selection mode
        if (selectedPasswordIds.length === 0) {
            isSelectionMode = false;

            // Update selection count and hide selection appbar
            selectionCount.textContent = selectedPasswordIds.length;
            selectionAppbar.classList.add("hidden");
        }
    } else {
        // If none or only some are selected, select all remaining filtered ones
        filtered.forEach((pw) => {
            if (!selectedPasswordIds.includes(pw.password_id)) {
                selectedPasswordIds.push(pw.password_id);
            }
        });
    }

    // Update the UI for all rendered rows inside the DOM list
    document.querySelectorAll('[id^="pw-row-"]').forEach((row) => {
        const id = parseInt(row.id.replace("pw-row-", ""));
        updateRowSelectionVisuals(id);
    });

    // Update the selection count and select all button
    selectionCount.textContent = selectedPasswordIds.length;
    syncSelectAllButtonState();
}

// Clear all selections globally
function deselectAll() {
    // Reset state tracking
    isSelectionMode = false;
    selectedPasswordIds = [];

    // Refresh every rendered row back to default state (three-dots menu)
    document.querySelectorAll('[id^="pw-row-"]').forEach((row) => {
        const id = parseInt(row.id.replace("pw-row-", ""));
        updateRowSelectionVisuals(id);
    });

    // Update selection count and hide selection appbar
    selectionCount.textContent = selectedPasswordIds.length;
    selectionAppbar.classList.add("hidden");
    syncSelectAllButtonState();
}
