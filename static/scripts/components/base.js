// ========== Session monitor ==========
const SessionMonitor = (() => {
    // add 2 seconds buffer to prevent accidentally refreshing the session
    const SESSION_TIMEOUT_MS = 5 * 60 * 1000 + 2000;
    const STORAGE_KEY = "sunako_session_expires_at";
    let timeoutId = null;
    let expiresAt = null;
    let isActive = false;

    function scheduleCheck(targetTime) {
        clearTimeout(timeoutId);
        expiresAt = targetTime;
        isActive = true;

        const delay = Math.max(0, expiresAt - Date.now());
        timeoutId = setTimeout(verifySession, delay);
    }

    // Verify the session
    async function verifySession() {
        try {
            const response = await fetch("/api/auth/whoami", {
                method: "GET",
                credentials: "same-origin",
            });

            if (response.status === 200) {
                isActive = true; // Unlock the monitor once a valid session is confirmed

                const stored = Number(localStorage.getItem(STORAGE_KEY));
                if (stored && stored > Date.now()) {
                    scheduleCheck(stored);
                } else {
                    resetTimer();
                }
            } else {
                handleExpiration();
            }
        } catch (error) {
            console.error("Session check failed:", error);
        }
    }

    // Reset countdown
    function resetTimer() {
        if (!isActive) return;

        const newExpiresAt = Date.now() + SESSION_TIMEOUT_MS;
        localStorage.setItem(STORAGE_KEY, String(newExpiresAt));
        scheduleCheck(newExpiresAt);
    }

    // Expiration handling
    function handleExpiration() {
        if (!isActive) return;
        isActive = false;
        expiresAt = null;
        clearTimeout(timeoutId);
        localStorage.removeItem(STORAGE_KEY);

        showAlert(
            "Session Expired",
            "Your session has timed out due to inactivity. Please log in again.",
        );
    }

    // Sync timer across all open tabs
    window.addEventListener("storage", (event) => {
        if (event.key !== STORAGE_KEY) return;

        if (!event.newValue) {
            // Another tab detected expiration
            handleExpiration();
        } else {
            const syncedExpiresAt = Number(event.newValue);
            if (syncedExpiresAt > Date.now()) {
                scheduleCheck(syncedExpiresAt);
            }
        }
    });

    // Handle browser tab sleep/wake throttling
    document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "visible" && isActive && expiresAt) {
            if (Date.now() >= expiresAt) {
                verifySession();
            }
        }
    });

    return {
        init: verifySession,
        reset: resetTimer,
    };
})();

// Initialize on page load
document.addEventListener("DOMContentLoaded", () => {
    SessionMonitor.init();
});

// ========== Encryption key modal ==========
const keySelectorModal = document.getElementById("key-selector-modal");

const keySelectorForm = document.getElementById("key-selector");
const optionKey = keySelectorForm.option_key;
const dialogContext = document.getElementById("dialog-context");

const userKeysAPI = "/api/user/keys";

// Show/Close key modal
async function openKeyModal() {
    await keySelectorModal.show();
}

async function closeKeyModal() {
    await keySelectorModal.close();
    keySelectorForm.set_key.disabled = true;

    optionKey ? checkEncryptionKey() : "";
}

// Set value of keySelector option
function setKeySelectorValue(targetValue) {
    const availableValues = Array.from(optionKey.options).map(
        (opt) => opt.value,
    );

    // Check if value is available
    if (availableValues.includes(targetValue)) {
        optionKey.value = targetValue;
    } else {
        optionKey.value = "manual";
    }
}

// ========== Check encryption key ==========
async function checkEncryptionKey() {
    let encryptionKey = sessionStorage.getItem("encryption_key");
    if (encryptionKey) {
        encryptionKey = JSON.parse(encryptionKey);

        // Set the key selector value
        if (optionKey) {
            setKeySelectorValue(encryptionKey.key);

            // If the value was manual
            if (optionKey.value == "manual") {
                keySelectorForm.custom_key.value = encryptionKey.key;

                keySelectorForm.generate_key.disabled = false;
                keySelectorForm.custom_key.disabled = false;
            } else {
                keySelectorForm.custom_key.value = encryptionKey.key;

                keySelectorForm.generate_key.disabled = true;
                keySelectorForm.custom_key.disabled = true;
            }
        } else {
            // If no option value (guest mode)
            // Remove encryption key except it was manual
            if (encryptionKey.name !== "manual") {
                sessionStorage.removeItem("encryption_key");

                // recall the function
                checkEncryptionKey();
            } else {
                keySelectorForm.custom_key.value = encryptionKey.key;
            }
        }

        // Change modal context
        dialogContext.textContent =
            "Choose a key to authorize the current session's encryption and decryption tasks.";
    } else {
        // Auto generate key, both for guest and logged-in user
        const keyGenerated = await generateKey("#custom_key");
        if (keyGenerated) {
            setEncryptionKey(keySelectorForm.custom_key.value);
        }
    }
}

// ========== Key selector form handler ==========
// Set encryption key
async function changeActiveKey(keyValue, keyName) {
    if (keyValue == "manual") {
        keySelectorForm.generate_key.disabled = false;
        manualKeyForm.classList.remove("hidden");
    } else {
        keyData = {
            name: keyName,
            key: keyValue,
        };

        sessionStorage.setItem("encryption_key", JSON.stringify(keyData));

        showSnackbar("Encryption key changed.");
    }
}

// ========== Option key listener ==========
if (optionKey) {
    optionKey.addEventListener("change", () => {
        // Enable submit key
        keySelectorForm.set_key.disabled = false;

        // Set value of custom key field
        const selectedOption = optionKey.selectedOptions[0];
        if (selectedOption) {
            const value = selectedOption.value;

            if (value !== "manual") {
                keySelectorForm.generate_key.disabled = true;
                keySelectorForm.custom_key.value = value;
            } else {
                keySelectorForm.generate_key.disabled = false;
                keySelectorForm.custom_key.value = "";
            }
        }

        // Check the custom key field
        if (optionKey.value == "manual") {
            // Enable custom key field and generate key button
            keySelectorForm.generate_key.disabled = false;
            keySelectorForm.custom_key.disabled = false;

            // Enable/disable submit key
            if (keySelectorForm.custom_key.value.trim() !== "") {
                keySelectorForm.set_key.disabled = false;
            } else {
                keySelectorForm.set_key.disabled = true;
            }
        } else {
            keySelectorForm.custom_key.disabled = true;
        }
    });
}

// ========== Custom key field ==========
function checkCustomKeyField() {
    if (keySelectorForm.custom_key.value.trim() !== "") {
        keySelectorForm.set_key.disabled = false;
    } else {
        keySelectorForm.set_key.disabled = true;
    }
}

keySelectorForm.custom_key.addEventListener("keyup", () => {
    checkCustomKeyField();
});

// ========== Generate key btn ==========
keySelectorForm.generate_key.addEventListener("click", async () => {
    const keyGenerated = await generateKey("#custom_key");

    if (keyGenerated) {
        keySelectorForm.set_key.disabled = false;
    }
});

// ========== On submit ==========
keySelectorForm.addEventListener("submit", (event) => {
    event.preventDefault();

    if (!keySelectorForm.set_key.disabled) {
        if (optionKey && optionKey.value !== "manual") {
            // Set active key base on choosed option
            const selectedOption = optionKey.selectedOptions[0];

            if (selectedOption) {
                const value = selectedOption.value;
                const customContext =
                    selectedOption.getAttribute("data-context");

                changeActiveKey(value, customContext);
                checkEncryptionKey();
            }
        } else {
            setEncryptionKey(keySelectorForm.custom_key.value);
        }

        closeKeyModal();
    }
});

// Check the encryption key
checkEncryptionKey();
