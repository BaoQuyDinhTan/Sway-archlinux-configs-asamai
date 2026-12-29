import QtQuick
import Quickshell
import Quickshell.Services.Pam

// Owns the single PAM transaction for the lock episode and the shared masked
// input draft. No unlock action or credential is exported over IPC; PAM
// message text is never displayed or logged.
QtObject {
    id: auth

    property string pamConfig: "swaylock"
    property string pamConfigDirectory: "/etc/pam.d"
    readonly property string pamUser: Quickshell.env("USER") || Quickshell.env("LOGNAME") || ""
    readonly property string configSource: pamConfigDirectory === "/etc/pam.d" ? "system" : "test"
    readonly property int authTimeoutMs: {
        const raw = Quickshell.env("TAHOE_AUTH_TIMEOUT_MS");
        const value = raw ? Number(raw) : NaN;
        return Number.isFinite(value) && value >= 50
            ? Math.min(value, 300000) : 30000;
    }

    // starting | prompt | verifying | failed | cancelled | authenticated
    property string phase: "starting"
    property string statusText: ""
    property bool statusIsError: false
    property string draft: ""
    property bool promptReady: false
    property bool accepted: false
    property bool transactionOpen: false
    property bool awaitingPrompt: false
    property bool sawErrorSinceResponse: false
    property string pendingResponse: ""

    signal authenticated()

    property PamContext pam: PamContext {
        id: pam
        config: auth.pamConfig
        configDirectory: auth.pamConfigDirectory
        user: auth.pamUser

        onResponseRequiredChanged: auth.handleResponseRequiredChanged()
        onPamMessage: auth.handlePamMessage()
        onCompleted: (result) => auth.handleCompleted(result)
        onError: (error) => auth.handleError(error)
    }

    property Timer txTimer: Timer {
        id: txTimer
        repeat: false
        onTriggered: auth.handleTimeout()
    }

    function authLog(message: string): void {
        console.info("TAHOE_AUTH " + message);
    }

    function setDraft(text: string): void {
        if (accepted || phase === "verifying")
            return;
        draft = text;
    }

    function clearSecrets(): void {
        draft = "";
        pendingResponse = "";
    }

    // Quickshell reports responseVisible for any non-ECHO_OFF PAM message
    // (including PAM_ERROR_MSG / PAM_INFO_MSG), so only an active transaction
    // that also requires a response counts as an unexpected visible prompt.
    function hasActiveVisiblePrompt(): bool {
        return transactionOpen && pam.active && pam.responseRequired
            && pam.responseVisible;
    }

    function startTimer(): void {
        txTimer.interval = authTimeoutMs;
        txTimer.restart();
    }

    function startTransaction(): bool {
        if (accepted)
            return false;
        txTimer.stop();
        if (pam.active)
            pam.abort();
        transactionOpen = false;
        promptReady = false;
        awaitingPrompt = false;
        sawErrorSinceResponse = false;
        phase = "starting";
        statusText = "";
        statusIsError = false;
        const started = pam.start();
        if (!started) {
            transactionOpen = false;
            awaitingPrompt = false;
            phase = "failed";
            statusText = "Authentication unavailable.";
            statusIsError = true;
            authLog("start_refused");
            return false;
        }
        transactionOpen = true;
        awaitingPrompt = true;
        startTimer();
        authLog("transaction_started source=" + configSource);
        return true;
    }

    function beginInitial(): void {
        if (accepted)
            return;
        if (!startTransaction()) {
            if (pam.active) {
                transactionOpen = true;
                awaitingPrompt = true;
            }
        }
    }

    function noteHiddenPrompt(): void {
        if (accepted || !transactionOpen || !pam.active
                || !pam.responseRequired || pam.responseVisible)
            return;
        if (promptReady)
            return;
        promptReady = true;
        // Waiting for the user is not a PAM timeout.
        txTimer.stop();
        if (phase === "starting" || phase === "cancelled") {
            phase = "prompt";
        } else if (phase === "verifying") {
            // A second hidden prompt inside the same PAM conversation: the
            // previous response was rejected by the module.
            phase = "prompt";
            statusText = sawErrorSinceResponse
                ? "Incorrect password. Try again."
                : "Authentication did not complete. Try again.";
            statusIsError = true;
        }
        if (awaitingPrompt) {
            awaitingPrompt = false;
            if (pendingResponse.length > 0) {
                const queued = pendingResponse;
                sendResponse(queued);
            }
        }
    }

    function handleResponseRequiredChanged(): void {
        if (!accepted && !pam.responseRequired)
            promptReady = false;
    }

    // Quickshell emits pamMessage once per PAM conversation message after all
    // response flags (messageIsError, responseVisible, responseRequired) have
    // been updated together. Prompt decisions are made only here so we never
    // observe partially-updated flags from the per-property change signals.
    function handlePamMessage(): void {
        if (accepted)
            return;
        if (!transactionOpen || !pam.active)
            return;
        if (pam.responseRequired && pam.responseVisible) {
            rejectUnexpectedPrompt();
            return;
        }
        // Only the error flag is consumed; raw PAM message text is never read,
        // displayed, or logged.
        if (pam.messageIsError)
            sawErrorSinceResponse = true;
        if (pam.responseRequired && !pam.responseVisible)
            noteHiddenPrompt();
    }

    function sendResponse(response: string): void {
        if (accepted || !transactionOpen || !pam.active || !pam.responseRequired
                || (pam.responseRequired && pam.responseVisible)) {
            clearSecrets();
            return;
        }
        phase = "verifying";
        promptReady = false;
        sawErrorSinceResponse = false;
        const answer = response;
        clearSecrets();
        startTimer();
        pam.respond(answer);
        authLog("response_submitted");
    }

    function submit(): void {
        if (accepted)
            return;
        if (phase === "verifying") {
            // Duplicate submit while a response is in flight is ignored.
            draft = "";
            return;
        }
        if (draft.length === 0)
            return;
        if (hasActiveVisiblePrompt()) {
            rejectUnexpectedPrompt();
            return;
        }
        if (transactionOpen && pam.active) {
            if (pam.responseRequired && promptReady) {
                const answer = draft;
                clearSecrets();
                sendResponse(answer);
            } else if (awaitingPrompt) {
                if (pendingResponse.length > 0) {
                    // Keep the first queued response; ignore later submits.
                    draft = "";
                    authLog("response_duplicate_ignored");
                } else {
                    pendingResponse = draft;
                    draft = "";
                    authLog("response_queued");
                }
            }
            return;
        }
        // Failed, cancelled, or previously unavailable transaction: start a
        // fresh transaction for this explicit user submission only.
        const answer = draft;
        clearSecrets();
        pendingResponse = answer;
        if (startTransaction()) {
            authLog("response_queued");
        } else {
            pendingResponse = "";
        }
    }

    function cancel(): void {
        if (accepted)
            return;
        txTimer.stop();
        transactionOpen = false;
        awaitingPrompt = false;
        promptReady = false;
        clearSecrets();
        sawErrorSinceResponse = false;
        if (pam.active)
            pam.abort();
        phase = "cancelled";
        statusText = "";
        statusIsError = false;
        authLog("cancelled");
    }

    function rejectUnexpectedPrompt(): void {
        if (accepted || !transactionOpen || !pam.active) {
            clearSecrets();
            return;
        }
        txTimer.stop();
        transactionOpen = false;
        awaitingPrompt = false;
        promptReady = false;
        clearSecrets();
        sawErrorSinceResponse = false;
        pam.abort();
        phase = "failed";
        statusText = "Authentication cannot continue.";
        statusIsError = true;
        authLog("unexpected_prompt_rejected");
    }

    function handleTimeout(): void {
        if (accepted || !transactionOpen)
            return;
        transactionOpen = false;
        awaitingPrompt = false;
        promptReady = false;
        clearSecrets();
        sawErrorSinceResponse = false;
        if (pam.active)
            pam.abort();
        phase = "failed";
        statusText = "Authentication timed out. Try again.";
        statusIsError = true;
        authLog("timeout");
    }

    function handleError(error): void {
        if (accepted)
            return;
        txTimer.stop();
        const wasOpen = transactionOpen;
        transactionOpen = false;
        awaitingPrompt = false;
        promptReady = false;
        clearSecrets();
        phase = "failed";
        statusText = "Authentication unavailable.";
        statusIsError = true;
        if (wasOpen || !pam.active)
            authLog("error");
    }

    function handleCompleted(result): void {
        if (accepted)
            return;
        if (result === PamResult.Success && !transactionOpen) {
            // Only a success from the active transaction may request release.
            clearSecrets();
            authLog("stale_success_ignored");
            return;
        }
        txTimer.stop();
        transactionOpen = false;
        awaitingPrompt = false;
        promptReady = false;
        if (result === PamResult.Success) {
            clearSecrets();
            accepted = true;
            phase = "authenticated";
            statusText = "";
            statusIsError = false;
            authLog("success");
            authenticated();
            return;
        }
        if (result === PamResult.Error && phase === "failed" && statusIsError) {
            // Keep the more specific error already reported by handleError().
            clearSecrets();
            return;
        }
        clearSecrets();
        phase = "failed";
        statusIsError = true;
        if (result === PamResult.MaxTries) {
            statusText = "Too many attempts. Try again later.";
            authLog("completed max_tries");
        } else if (result === PamResult.Error) {
            statusText = "Authentication failed. Try again.";
            authLog("completed error");
        } else {
            statusText = "Incorrect password. Try again.";
            authLog("completed failed");
        }
    }

    Component.onCompleted: beginInitial()
}
