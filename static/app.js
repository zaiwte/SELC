(() => {
  const chatArea = document.getElementById("chat-area");
  const chatForm = document.getElementById("chat-form");
  const messageInput = document.getElementById("message-input");
  const sendBtn = document.getElementById("send-btn");
  const attachBtn = document.getElementById("attach-btn");
  const fileInput = document.getElementById("file-input");
  const fileChip = document.getElementById("file-chip");
  const fileChipName = document.getElementById("file-chip-name");
  const fileClearBtn = document.getElementById("file-clear-btn");
  const roleBadge = document.getElementById("role-badge");
  const helpBtn = document.getElementById("help-btn");
  const composerWrap = document.querySelector(".composer-wrap");

  const SESSION_KEY = "selc_session_id";
  let sessionId = sessionStorage.getItem(SESSION_KEY) || "";
  let selectedFile = null;
  const cmdHistory = [];
  let historyIdx = -1;

  function escapeHtml(text) {
    return text
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatInline(line) {
    let s = escapeHtml(line);
    s = s.replace(/`([^`]+)`/g, "<code>$1</code>");
    s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
    s = s.replace(/_([^_]+)_/g, "<em>$1</em>");
    return s;
  }

  function renderRichText(raw) {
    const lines = String(raw || "").split("\n");
    const html = [];
    let inList = false;

    for (const line of lines) {
      const trimmed = line.trim();
      if (trimmed.startsWith("- ")) {
        if (!inList) {
          html.push("<ul>");
          inList = true;
        }
        html.push(`<li>${formatInline(trimmed.slice(2))}</li>`);
        continue;
      }
      if (inList) {
        html.push("</ul>");
        inList = false;
      }
      if (trimmed.startsWith("> ")) {
        html.push(`<blockquote>${formatInline(trimmed.slice(2))}</blockquote>`);
      } else if (trimmed === "") {
        // spacer handled by paragraph margins
      } else {
        html.push(`<p>${formatInline(line)}</p>`);
      }
    }
    if (inList) {
      html.push("</ul>");
    }
    return html.join("");
  }

  function renderAttachments(attachments) {
    if (!attachments || !attachments.length) return null;
    const grid = document.createElement("div");
    grid.className = "attachments-grid";

    for (const att of attachments) {
      const card = document.createElement("div");
      card.className = "attachment-card";

      const meta = document.createElement("div");
      meta.className = "attachment-meta";
      const title = document.createElement("span");
      title.className = "attachment-title";
      title.textContent = att.title || att.file_name;

      const sub = document.createElement("span");
      sub.className = "attachment-sub";
      sub.textContent = `${att.subject || ""}${att.topic ? " · " + att.topic : ""}`;

      meta.appendChild(title);
      meta.appendChild(sub);
      card.appendChild(meta);

      if (att.media_kind === "image") {
        const img = document.createElement("img");
        img.src = att.url;
        img.alt = att.title || att.file_name;
        img.className = "attachment-preview-img";
        card.appendChild(img);
      } else if (att.media_kind === "video") {
        const video = document.createElement("video");
        video.src = att.url;
        video.controls = true;
        video.className = "attachment-preview-video";
        card.appendChild(video);
      } else if (att.media_kind === "audio") {
        const audio = document.createElement("audio");
        audio.src = att.url;
        audio.controls = true;
        audio.className = "attachment-preview-audio";
        card.appendChild(audio);
      }

      const link = document.createElement("a");
      link.href = att.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      link.className = "attachment-link";
      link.textContent = `Abrir / Descargar (${att.file_name})`;
      card.appendChild(link);

      grid.appendChild(card);
    }
    return grid;
  }

  function appendMessage(sender, text, attachments = []) {
    const row = document.createElement("div");
    row.className = `msg-row ${sender}`;

    const label = document.createElement("div");
    label.className = "msg-sender";
    label.textContent = sender === "bot" ? "SELC" : "Tú";
    row.appendChild(label);

    const bubble = document.createElement("div");
    bubble.className = "msg-bubble";
    bubble.innerHTML = renderRichText(text);

    const attGrid = renderAttachments(attachments);
    if (attGrid) {
      bubble.appendChild(attGrid);
    }

    row.appendChild(bubble);
    chatArea.appendChild(row);
    chatArea.scrollTop = chatArea.scrollHeight;
  }

  function updateRoleBadge(role, student) {
    roleBadge.className = "role-badge";
    if (role === "admin") {
      roleBadge.classList.add("role-admin");
      roleBadge.textContent = "Admin (Profesor)";
    } else if (role === "student" && student) {
      roleBadge.classList.add("role-student");
      roleBadge.textContent = `${student.full_name} · ${student.section_year}`;
    } else {
      roleBadge.classList.add("role-guest");
      roleBadge.textContent = "Invitado";
    }
  }

  function setSelectedFile(file) {
    selectedFile = file || null;
    if (selectedFile) {
      fileChipName.textContent = `📎 ${selectedFile.name}`;
      fileChip.classList.remove("hidden");
    } else {
      fileInput.value = "";
      fileChipName.textContent = "";
      fileChip.classList.add("hidden");
    }
  }

  function setExpectUpload(expect, hint) {
    if (expect) {
      attachBtn.classList.add("highlight");
      attachBtn.title = hint || "Adjuntar archivo";
    } else {
      attachBtn.classList.remove("highlight");
      attachBtn.title = "Adjuntar archivo (material o tarea)";
    }
  }

  async function initSession() {
    const headers = {};
    if (sessionId) headers["X-SELC-Session"] = sessionId;
    const res = await fetch("/api/session", { headers });
    const data = await res.json();
    sessionId = data.session_id;
    sessionStorage.setItem(SESSION_KEY, sessionId);
    updateRoleBadge(data.role, data.student);
    appendMessage("bot", data.welcome);
  }

  async function sendMessage(rawText) {
    const text = (rawText || "").trim();
    if (!text && !selectedFile) return;

    const userDisplay = selectedFile
      ? (text ? `${text}\n📎 ${selectedFile.name}` : `📎 ${selectedFile.name}`)
      : text;
    appendMessage("user", userDisplay);

    if (text) {
      cmdHistory.unshift(text);
      if (cmdHistory.length > 40) cmdHistory.pop();
      historyIdx = -1;
    }

    messageInput.value = "";
    sendBtn.disabled = true;

    try {
      let response;
      if (selectedFile) {
        const formData = new FormData();
        formData.append("message", text);
        formData.append("file", selectedFile);
        formData.append("session_id", sessionId);
        response = await fetch("/api/chat", {
          method: "POST",
          headers: { "X-SELC-Session": sessionId },
          body: formData,
        });
      } else {
        response = await fetch("/api/chat", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-SELC-Session": sessionId,
          },
          body: JSON.stringify({ message: text }),
        });
      }

      const data = await response.json();
      if (!response.ok) {
        appendMessage("bot", data.error || "Ocurrió un error al procesar el mensaje.");
      } else {
        if (data.session_id) {
          sessionId = data.session_id;
          sessionStorage.setItem(SESSION_KEY, sessionId);
        }
        updateRoleBadge(data.role, data.student);
        setExpectUpload(Boolean(data.expect_upload), data.upload_hint);
        appendMessage("bot", data.reply, data.attachments || []);
      }
    } catch (err) {
      appendMessage("bot", "No se pudo conectar con el servidor local de SELC.");
    } finally {
      setSelectedFile(null);
      sendBtn.disabled = false;
      messageInput.focus();
    }
  }

  chatForm.addEventListener("submit", (e) => {
    e.preventDefault();
    sendMessage(messageInput.value);
  });

  attachBtn.addEventListener("click", () => fileInput.click());

  fileInput.addEventListener("change", () => {
    if (fileInput.files && fileInput.files[0]) {
      setSelectedFile(fileInput.files[0]);
      messageInput.focus();
    }
  });

  fileClearBtn.addEventListener("click", () => setSelectedFile(null));

  helpBtn.addEventListener("click", () => sendMessage("/ayuda"));

  messageInput.addEventListener("keydown", (e) => {
    if (e.key === "ArrowUp" && cmdHistory.length) {
      e.preventDefault();
      historyIdx = Math.min(historyIdx + 1, cmdHistory.length - 1);
      messageInput.value = cmdHistory[historyIdx];
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      if (historyIdx > 0) {
        historyIdx -= 1;
        messageInput.value = cmdHistory[historyIdx];
      } else {
        historyIdx = -1;
        messageInput.value = "";
      }
    }
  });

  composerWrap.addEventListener("dragover", (e) => {
    e.preventDefault();
    composerWrap.classList.add("drag-over");
  });

  composerWrap.addEventListener("dragleave", () => {
    composerWrap.classList.remove("drag-over");
  });

  composerWrap.addEventListener("drop", (e) => {
    e.preventDefault();
    composerWrap.classList.remove("drag-over");
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]) {
      setSelectedFile(e.dataTransfer.files[0]);
    }
  });

  initSession();
})();
