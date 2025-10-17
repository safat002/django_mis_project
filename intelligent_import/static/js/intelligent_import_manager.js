/* intelligent_import/static/js/intelligent_import_manager.js
 * * Front-end controller for the intelligent import workflow.
 */

function getElementSafe(id) {
	return document.getElementById(id) || null;
}

function qs(selector, root = document) {
	return (root || document).querySelector(selector);
}

function qsa(selector, root = document) {
	return Array.from((root || document).querySelectorAll(selector));
}

class IntelligentImportManager {
	constructor() {
		this.csrfToken = this.getCsrfToken();
		this.connections = this.loadConnections();
		this.activeConnectionId =
			document.getElementById("active-connection-id")?.value || null;

		this.currentSession = null;
		this.currentStatus = null;
		this.analysisResults = {};
		this.targetColumns = {};
		this.columnMapping = {};
		this.suggestedMapping = {};
		this.templateOptions = [];
		this.selectedTemplateId = null;
		this.detectedTemplateId = null;
		this.detectedTemplateReason = null;

		this.userType = window.currentUser?.user_type || "";
		this.canEditMapping = ["Admin", "Moderator"].includes(this.userType);

		this.stepOrder = ["upload", "mapping", "validate", "done"];
		this.sectionMap = {
			upload: document.getElementById("upload-step"),
			mapping: document.getElementById("mapping-step"),
			validate: document.getElementById("validate-step"),
			done: document.getElementById("done-step"),
		};
		this.stepIndicatorMap = {
			upload: document.getElementById("step-upload"),
			mapping: document.getElementById("step-mapping"),
			validate: document.getElementById("step-validate"),
			done: document.getElementById("step-done"),
		};

		// Initialize DOM elements
		this.progressBanner = document.getElementById("progress-text");
		this.cancelButton = document.getElementById("cancel-import-btn");
		this.mappingContainer = document.getElementById("column-mapping-container");
		this.mappingTableContainer =
			this.mappingContainer?.querySelector(".card-body") ||
			this.mappingContainer;
		this.saveMappingBtn = document.getElementById("save-mapping-btn");
		this.validationContainer = document.getElementById(
			"data-validation-results"
		);
		this.masterDataLink = document.getElementById("master-data-approval-link");
		this.previewTableHead = document.querySelector("#data-preview-table thead");
		this.previewTableBody = document.querySelector("#data-preview-table tbody");
		this.recentSessionsContainer = document.getElementById("recent-sessions");
		this.templateSelect = document.getElementById("report-template-select");
		this.templateDetectionMessage = document.getElementById(
			"template-detection-message"
		);
		this.mappingPermissionsInfo = document.getElementById(
			"mapping-permissions-info"
		);
		this.mappingReadonlyBanner = document.getElementById(
			"mapping-readonly-banner"
		);
		this.createTemplateContainer = document.getElementById(
			"create-template-container"
		);

		this.$addToTemplateBtn = document.getElementById("add-to-template-btn");
		this.$createTemplateBtn = document.getElementById("create-template-btn");

		this.bindEvents();
		this.updateConnectionDisplay();
		this.refreshSessions();
		this.goToStep("upload");
		this.updateMappingEditState();
		this.updateSessionActionButtons();
	}

	getElementSafe(id) {
		return getElementSafe(id);
	}

	bindEvents() {
		// Template builder actions
		this.getElementSafe("add-to-template-btn")?.addEventListener("click", () =>
			this.openTemplateBuilderFromCurrentFile()
		);
		this.getElementSafe("create-template-btn")?.addEventListener("click", () =>
			this.openTemplateBuilderManual()
		);
		this.getElementSafe("tpl-add-header")?.addEventListener("click", () =>
			this.addTemplateHeaderRow()
		);
		this.getElementSafe("tpl-save-btn")?.addEventListener("click", () =>
			this.saveTemplateAndApply()
		);

		// File upload actions
		const browseBtn = this.getElementSafe("browse-import-btn");
		const fileInput = this.getElementSafe("import-file");
		const dropArea = this.getElementSafe("file-upload-area");
		if (browseBtn && fileInput) {
			browseBtn.addEventListener("click", () => fileInput.click());
		}
		if (fileInput) {
			fileInput.addEventListener("change", (e) => {
				const f = e.target?.files?.[0];
				if (f) this.uploadFile(f);
			});
		}
		if (dropArea) {
			["dragenter", "dragover"].forEach((evt) =>
				dropArea.addEventListener(evt, (e) => {
					e.preventDefault();
					e.stopPropagation();
					dropArea.classList?.add("drag-over");
				})
			);
			["dragleave", "drop"].forEach((evt) =>
				dropArea.addEventListener(evt, (e) => {
					e.preventDefault();
					e.stopPropagation();
					dropArea.classList?.remove("drag-over");
				})
			);
			dropArea.addEventListener("drop", (e) => {
				const f = e.dataTransfer?.files?.[0];
				if (f) this.uploadFile(f);
			});
		}

		// Workflow buttons
		this.getElementSafe("proceed-mapping-btn")?.addEventListener(
			"click",
			() => {
				this.renderColumnMapping();
				this.goToStep("mapping");
			}
		);
		this.getElementSafe("save-mapping-btn")?.addEventListener("click", () =>
			this.persistMapping()
		);
		this.getElementSafe("execute-import-btn")?.addEventListener("click", () =>
			this.executeImport()
		);
		this.getElementSafe("cancel-import-btn")?.addEventListener("click", () =>
			this.cancelCurrentSession()
		);
		this.getElementSafe("delete-import-btn")?.addEventListener("click", () =>
			this.deleteCurrentSession()
		);

		// Template selection change
		if (this.templateSelect) {
			this.templateSelect.addEventListener("change", (e) =>
				this.onTemplateSelectionChange(e)
			);
		}

		// Recent sessions click-to-enter (event delegation)
		if (this.recentSessionsContainer) {
			this.recentSessionsContainer.addEventListener("click", (e) => {
				const card = e.target?.closest?.(".session-card");
				const id = card?.dataset?.sessionId;
				if (id) this.enterSession(id);
			});
		}
	}

	updateTemplateButtonsVisibility(forceShow = false) {
		const hasAnalysis = !!(
			this.analysisResults && Object.keys(this.analysisResults).length
		);
		const hasSession = !!this.currentSession; // resumed session is enough to enable
		const show = hasAnalysis || (forceShow && hasSession);

		this.$addToTemplateBtn &&
			this.$addToTemplateBtn.classList.toggle("d-none", !show);
		this.$createTemplateBtn &&
			this.$createTemplateBtn.classList.toggle("d-none", !show);
	}

	async openTemplateBuilderFromCurrentFile() {
		const fileName =
			this.analysisResults?.file_analysis?.original_filename || "New Report";
		const headers = this.analysisResults?.file_analysis?.columns || [];

		await this.openTemplateBuilder({
			name: fileName.replace(/\.[^/.]+$/, "").trim(),
			headers: headers,
		});
	}

	async openTemplateBuilderManual() {
		await this.openTemplateBuilder({
			name: "",
			headers: [],
		});
	}

	async openTemplateBuilder({ name, headers }) {
		const modal = this.getElementSafe("templateBuilderModal");
		if (!modal) {
			console.error("Template builder modal not found");
			return;
		}

		// Set basic template info
		this.getElementSafe("tpl-name").value = name || "";
		this.getElementSafe("tpl-target-table").value =
			this.analysisResults?.suggested_target?.table_name || "";

		// Build header rows
		const tbody = modal.querySelector("#tpl-headers-table tbody");
		tbody.innerHTML = "";

		if (headers && headers.length > 0) {
			// Get mapping suggestions
			let suggestions = {};
			try {
				const resp = await this.fetchJson(
					"/intelligent-import/api/suggest-mapping/",
					{
						method: "POST",
						body: JSON.stringify({
							headers: headers,
							session_id: this.currentSession || null,
						}),
					}
				);
				suggestions = resp?.suggestions || {};
			} catch (e) {
				console.warn("Could not load mapping suggestions:", e);
			}

			// Create rows for each header
			headers.forEach((header) => {
				this.addTemplateHeaderRow(header, suggestions[header] || []);
			});
		} else {
			// Add one empty row if no headers
			this.addTemplateHeaderRow();
		}

		// Show modal using Bootstrap
		if (window.bootstrap && bootstrap.Modal) {
			const modalInstance = new bootstrap.Modal(modal);
			modalInstance.show();
		} else {
			// Fallback if Bootstrap not available
			modal.style.display = "block";
			modal.classList.add("show");
		}
	}

	addTemplateHeaderRow(sourceHeader = "", suggested = []) {
		const tbody =
			this.getElementSafe("tpl-headers-table")?.querySelector("tbody");
		if (!tbody) return;

		const row = document.createElement("tr");
		// Build human-readable suggestions with a tiny badge for new dimensions
		const sugsHtml = (suggested || [])
			.slice(0, 3)
			.map((s) => {
				const pct = Math.round((s.score || 0) * 100);
				const base = `${s.table}.${s.column} (${pct}%)`;
				if (s.create) {
					// Tiny badge when the suggestion implies creating a new dim table
					const fk = s.fk_to ? ` (→ ${s.fk_to})` : "";
					return `${base} <span class="badge bg-success ms-1" title="Will be created and linked to the fact via *_id">new</span>${fk}`;
				}
				return base;
			})
			.join(" · ");
		row.innerHTML = `
            <td>
                <input class=\"form-control form-control-sm src\" value=\"${this.escapeHtml(
									sourceHeader
								)}\" 
                       ${sourceHeader ? "readonly" : ""}>
            </td>
            <td><input class=\"form-control form-control-sm tbl\" placeholder=\"fact_table"></td>
            <td>
                <input class=\"form-control form-control-sm col\" placeholder=\"column_name">
                ${
									suggested.length
										? `
                    <div class=\"small text-muted mt-1 sug\">
                        Suggestions: ${suggested
													.slice(0, 3)
													.map(
														(s) =>
															`${s.table}.${s.column} (${Math.round(
																s.score * 100
															)}%)`
													)
													.join(" · ")}
                    </div>
                `
										: ""
								}
            </td>
            <td>
                <select class=\"form-select form-select-sm typ\">
                    <option value=\"\">(auto)</option>
                    <option value=\"text\">text</option>
                    <option value=\"integer\">integer</option>
                    <option value=\"decimal\">decimal</option>
                    <option value=\"date\">date</option>
                    <option value=\"datetime\">datetime</option>
                    <option value=\"boolean\">boolean</option>
                </select>
            </td>
            <td>
                <select class=\"form-select form-select-sm mst\">
                    <option value=\"\">(none)</option>
                    <option value=\"mis_app.Unit\">units</option>
                    <option value=\"mis_app.Buyer\">buyers</option>
                    <option value=\"mis_app.Style\">styles</option>
                    <option value=\"mis_app.Line\">lines</option>
                </select>
            </td>
            <td><input class=\"form-control form-control-sm out\" placeholder=\"e.g., unit_code"></td>
            <td class=\"text-center\">
                <input type=\"checkbox\" class=\"form-check-input req\">
            </td>
            <td><input class=\"form-control form-control-sm def\" placeholder=\"Default value"></td>
	        `;

		// Replace suggestions area with formatted suggestions including 'new' badge
		const sugDiv = row.querySelector(".sug");
		if (sugDiv) {
			sugDiv.innerHTML = `Suggestions: ${sugsHtml}`;
		}

		tbody.appendChild(row);

		// Auto-fill if we have a strong suggestion
		if (suggested.length > 0 && suggested[0].score >= 0.75) {
			const firstSuggestion = suggested[0];
			row.querySelector(".tbl").value = firstSuggestion.table;
			row.querySelector(".col").value = firstSuggestion.column;
		}
	}

	escapeHtml(unsafe) {
		return unsafe
			.replace(/&/g, "&amp;")
			.replace(/</g, "&lt;")
			.replace(/>/g, "&gt;")
			.replace(/"/g, "&quot;")
			.replace(/'/g, "&#039;");
	}

	async saveTemplateAndApply() {
		const modal = this.getElementSafe("templateBuilderModal");
		if (!modal) return;

		const name = this.getElementSafe("tpl-name").value.trim();
		const targetTable = this.getElementSafe("tpl-target-table").value.trim();

		if (!name) {
			this.showError("Report Name is required");
			return;
		}

		// Collect header mappings
		const rows = [...modal.querySelectorAll("#tpl-headers-table tbody tr")];
		const headers = rows
			.map((row) => {
				const sourceHeader = row.querySelector(".src")?.value?.trim() || "";
				const targetTable = row.querySelector(".tbl")?.value?.trim() || "";
				const targetColumn = row.querySelector(".col")?.value?.trim() || "";

				// Only include rows with source header
				if (!sourceHeader) return null;

				return {
					source_header: sourceHeader,
					target_table: targetTable,
					target_column: targetColumn,
					data_type: row.querySelector(".typ")?.value || "",
					master_data_source: row.querySelector(".mst")?.value || "",
					master_output_field: row.querySelector(".out")?.value?.trim() || "",
					is_required: !!row.querySelector(".req")?.checked,
					default_value: row.querySelector(".def")?.value || "",
				};
			})
			.filter((header) => header !== null);

		if (headers.length === 0) {
			this.showError("Add at least one header mapping");
			return;
		}

		try {
			const resp = await this.fetchJson(
				"/intelligent-import/api/report-templates/",
				{
					method: "POST",
					body: JSON.stringify({
						name: name,
						target_table: targetTable,
						headers: headers,
						ownership_type: "team",
					}),
				}
			);

			if (!resp?.success) {
				throw new Error(resp?.error || "Failed to save template");
			}

			const templateId = resp.template?.id;
			if (templateId && this.currentSession) {
				// Apply the new template to current session
				await this.updateReportTemplate(templateId);
			}

			this.showSuccess("Template created and applied successfully");

			// Refresh templates list
			await this.fetchAndRenderTemplates();

			// Hide modal
			if (window.bootstrap && bootstrap.Modal) {
				const modalInstance = bootstrap.Modal.getInstance(modal);
				modalInstance?.hide();
			} else {
				modal.style.display = "none";
			}
		} catch (error) {
			this.showError(error.message || "Failed to save template");
		}
	}

	async fetchAndRenderTemplates() {
		try {
			const response = await this.fetchJson(
				"/intelligent-import/api/report-templates/"
			);
			if (response.success) {
				this.templateOptions = response.templates || [];
				if (typeof this.renderTemplateOptions === "function") {
					this.renderTemplateOptions();
				}
			}
		} catch (error) {
			console.warn("Failed to load templates:", error);
			this.templateOptions = [];
		}
	}

	getCsrfToken() {
		const name = "csrftoken";
		const cookieValue = document.cookie
			.split(";")
			.map((cookie) => cookie.trim())
			.find((cookie) => cookie.startsWith(`${name}=`));
		return cookieValue ? decodeURIComponent(cookieValue.split("=")[1]) : "";
	}

	loadConnections() {
		try {
			const scriptTag = document.getElementById(
				"intelligent-import-connections"
			);
			if (!scriptTag) {
				return [];
			}
			return JSON.parse(scriptTag.textContent || "[]");
		} catch (error) {
			console.warn("Unable to parse connections JSON:", error);
			return [];
		}
	}

	updateConnectionDisplay() {
		const nameEl = document.getElementById("connection-display-name");
		const detailsEl = document.getElementById("connection-display-details");

		if (!nameEl || !detailsEl) {
			return;
		}

		const connection = this.connections.find(
			(conn) => String(conn.id) === String(this.activeConnectionId)
		);

		if (!connection) {
			nameEl.textContent = "No database selected";
			detailsEl.textContent =
				"Destination database information will appear here.";
			return;
		}

		nameEl.textContent = connection.nickname || "Selected Database";
		const parts = [];
		if (connection.db_type_display) {
			parts.push(connection.db_type_display);
		}
		if (connection.db_name) {
			parts.push(connection.db_name);
		}
		if (connection.schema) {
			parts.push(`Schema: ${connection.schema}`);
		}
		detailsEl.textContent = parts.length
			? parts.join(" | ")
			: "Destination database selected.";
	}

	setProgressMessage(message, level = "info", progress = null) {
		if (!this.progressBanner) {
			return;
		}
		const levelClass =
			{
				info: "alert-info",
				success: "alert-success",
				warning: "alert-warning",
				error: "alert-danger",
			}[level] || "alert-info";

		this.progressBanner.className = `alert ${levelClass}`;

		let progressHtml = "";
		if (progress !== null) {
			if (typeof progress === "number") {
				progressHtml = `
					<div class="progress mt-2" style="height: 20px;">
						<div class="progress-bar" role="progressbar" style="width: ${progress}%;" aria-valuenow="${progress}" aria-valuemin="0" aria-valuemax="100">
							${progress}%
						</div>
					</div>
				`;
			} else {
				progressHtml = `
					<div class="progress mt-2" style="height: 20px;">
						<div class="progress-bar progress-bar-striped progress-bar-animated" role="progressbar" style="width: 100%;" aria-valuenow="100" aria-valuemin="0" aria-valuemax="100"></div>
					</div>
				`;
			}
		}

		this.progressBanner.innerHTML = `<div>${message}</div>${progressHtml}`;
		this.progressBanner.style.display = "block";
	}

	clearProgressMessage() {
		if (!this.progressBanner) {
			return;
		}
		this.progressBanner.style.display = "none";
		this.progressBanner.innerHTML = "";
	}

	getTemplateById(templateId) {
		if (!templateId || !this.templateOptions) return null;
		return (
			this.templateOptions.find(
				(option) => String(option.id) === String(templateId)
			) || null
		);
	}

	renderTemplateOptions() {
		if (!this.templateSelect) {
			return;
		}

		const options = this.templateOptions || [];

		if (!options.length) {
			this.templateSelect.innerHTML =
				'<option value="">No report templates available</option>';
			this.templateSelect.disabled = true;
			return;
		}

		const optionHtml = [
			'<option value="">-- Select report template --</option>',
		];
		options.forEach((option) => {
			const label = option.target_table
				? `${option.name} (${option.target_table})`
				: option.name;
			optionHtml.push(`<option value="${option.id}">${label}</option>`);
		});

		this.templateSelect.innerHTML = optionHtml.join("");
		this.templateSelect.disabled = false;

		// Set the selected value
		const preferredId =
			this.selectedTemplateId || this.detectedTemplateId || "";
		if (preferredId) {
			this.templateSelect.value = preferredId;
		}

		// Update detection message
		if (this.templateDetectionMessage) {
			let message = "";
			let cssClass = "text-muted";

			const selectedTemplate = this.getTemplateById(this.selectedTemplateId);
			const detectedTemplate = this.getTemplateById(this.detectedTemplateId);

			if (selectedTemplate) {
				message = `Selected template: ${selectedTemplate.name}`;
				if (this.detectedTemplateReason === "manual_selection") {
					message += " (set manually)";
				}
				cssClass = "text-success";
			} else if (detectedTemplate) {
				const reason =
					this.detectedTemplateReason === "filename_pattern"
						? "filename pattern"
						: this.detectedTemplateReason === "column_similarity"
						? "column similarity"
						: "system analysis";
				message = `Auto-detected template: ${detectedTemplate.name} (${reason})`;
				cssClass = "text-success";
			} else if (options.length) {
				message = "No template detected. Please select the matching report.";
			} else {
				message = "Create a report template to enable intelligent import.";
			}

			this.templateDetectionMessage.textContent = message;
			this.templateDetectionMessage.className = `small mt-2 ${cssClass}`;
		}
	}

	updateMappingEditState() {
		if (this.mappingPermissionsInfo) {
			if (this.canEditMapping) {
				this.mappingPermissionsInfo.style.display = "none";
			} else {
				this.mappingPermissionsInfo.style.display = "block";
				this.mappingPermissionsInfo.textContent =
					"Only moderators and admins can adjust mappings. You can review the current mapping below.";
			}
		}

		if (this.mappingReadonlyBanner) {
			if (this.canEditMapping) {
				this.mappingReadonlyBanner.style.display = "none";
			} else {
				const hasMapping = Object.keys(this.columnMapping || {}).length > 0;
				this.mappingReadonlyBanner.style.display = hasMapping
					? "block"
					: "none";
				this.mappingReadonlyBanner.textContent = hasMapping
					? "Mapping is read-only for your role. Contact a moderator or admin for changes."
					: "Awaiting mapping definition from a moderator or admin.";
			}
		}

		if (this.saveMappingBtn) {
			this.saveMappingBtn.style.display = this.canEditMapping
				? "inline-flex"
				: "none";
		}

		if (this.mappingTableContainer) {
			const inputs =
				this.mappingTableContainer.querySelectorAll("select, input");
			inputs.forEach((input) => {
				input.disabled = !this.canEditMapping;
			});
		}

		if (this.createTemplateContainer) {
			this.createTemplateContainer.style.display = this.canEditMapping
				? "flex"
				: "none";
		}
	}

	updateSessionActionButtons() {
		if (this.cancelButton) {
			const cancellable = [
				"file_uploaded",
				"analyzing",
				"template_suggested",
				"mapping_defined",
				"mapping_approved",
				"data_validated",
				"pending_approval",
			];
			this.cancelButton.disabled = !this.currentSession || !cancellable.includes(this.currentStatus || "");
		}
		if (this.deleteButton) {
			this.deleteButton.disabled = !this.currentSession;
		}
	}

	onTemplateSelectionChange(event) {
		if (!event || !this.currentSession) {
			const previous = this.selectedTemplateId || this.detectedTemplateId || "";
			if (this.templateSelect) {
				this.templateSelect.value = previous;
			}
			this.showError("No active session available. Upload a file first.");
			return;
		}
		const templateId = event.target.value || null;
		const currentSelection =
			this.selectedTemplateId || this.detectedTemplateId || null;
		if ((templateId || "") === (currentSelection || "")) {
			return;
		}
		this.updateReportTemplate(templateId);
	}

	async updateReportTemplate(templateId) {
		if (!this.currentSession) {
			this.showError("Load a session before updating the report template.");
			this.renderTemplateOptions();
			return;
		}

		try {
			this.setProgressMessage("Updating report template...", "info", true);
			const response = await this.fetchJson(
				`/intelligent-import/api/session/${this.currentSession}/report-template/`,
				{
					method: "POST",
					body: JSON.stringify({ template_id: templateId }),
				}
			);

			this.selectedTemplateId = response.selected_template_id || null;
			if (templateId && !this.selectedTemplateId) {
				this.selectedTemplateId = templateId;
			}
			if (templateId) {
				this.detectedTemplateId = this.selectedTemplateId;
				this.detectedTemplateReason = "manual_selection";
			} else {
				this.detectedTemplateId = null;
				this.detectedTemplateReason = "manual_selection";
			}

			const templateInfo = this.getTemplateById(this.selectedTemplateId);
			if (!this.analysisResults) {
				this.analysisResults = {};
			}
			if (templateInfo) {
				const previousScore = this.analysisResults.template_match
					? this.analysisResults.template_match.score
					: null;
				this.analysisResults.template_match = {
					template_id: templateInfo.id,
					template_name: templateInfo.name,
					score: previousScore,
					reasons: ["manual_selection"],
				};
			} else {
				this.analysisResults.template_match = null;
			}

			this.renderTemplateOptions();
			this.renderAnalysisSummary();
			this.clearProgressMessage();
			this.showSuccess("Report template updated.");
		} catch (error) {
			this.showError(error.message || "Failed to update report template.");
			this.renderTemplateOptions();
		}
	}

	goToStep(stepName) {
		Object.entries(this.sectionMap).forEach(([name, element]) => {
			if (!element) {
				return;
			}
			element.style.display = name === stepName ? "block" : "none";
		});
		this.updateStepIndicators(stepName);
	}

	updateStepIndicators(activeStep) {
		let activeReached = false;
		this.stepOrder.forEach((stepName) => {
			const indicator = this.stepIndicatorMap[stepName];
			if (!indicator) {
				return;
			}
			indicator.classList.remove("active", "completed");
			if (stepName === activeStep) {
				indicator.classList.add("active");
				activeReached = true;
			} else if (!activeReached) {
				indicator.classList.add("completed");
			}
		});
	}

	showError(message) {
		const displayMessage =
			typeof message === "string"
				? message
				: message?.message || String(message);
		console.error(displayMessage);
		if (window.showError) {
			window.showError(displayMessage);
		} else {
			window.alert(displayMessage);
		}
	}

	showSuccess(message) {
		if (window.showSuccess) {
			window.showSuccess(message);
		} else {
			window.alert(message);
		}
	}

	showWarning(message) {
		if (window.showWarning) {
			window.showWarning(message);
		} else {
			window.alert(message);
		}
	}

	showInfo(message) {
		if (window.showInfo) {
			window.showInfo(message);
		} else {
			window.alert(message);
		}
	}

	disableControls(disabled) {
		const controls = [
			"browse-import-btn",
			"proceed-mapping-btn",
			"save-mapping-btn",
			"execute-import-btn",
			"cancel-import-btn",
			"delete-import-btn",
		];
		controls.forEach((id) => {
			const btn = document.getElementById(id);
			if (btn) {
				btn.disabled = disabled;
			}
		});
	}

	makeUncacheableUrl(url) {
		try {
			const u = new URL(url, window.location.origin);
			u.searchParams.set("_ts", Date.now().toString());
			return u.pathname + u.search;
		} catch {
			// fallback if url is relative without origin
			const sep = url.includes("?") ? "&" : "?";
			return `${url}${sep}_ts=${Date.now()}`;
		}
	}

	async fetchJson(url, options = {}) {
		const defaultOptions = {
			credentials: "same-origin",
			headers: {},
		};
		const merged = { ...defaultOptions, ...options };

		if (!merged.headers["X-CSRFToken"] && this.csrfToken) {
			merged.headers["X-CSRFToken"] = this.csrfToken;
		}

		const method = (merged.method || "GET").toUpperCase();
		if (method === "GET") {
			url = this.makeUncacheableUrl(url);
			merged.cache = "no-store";
		}

		if (merged.body && !(merged.body instanceof FormData)) {
			merged.headers["Content-Type"] = "application/json";
		}

		const response = await fetch(url, merged);
		const text = await response.text();
		let payload;
		try {
			payload = text ? JSON.parse(text) : {};
		} catch (error) {
			throw new Error(`Invalid JSON response from ${url}: ${text}`);
		}
		if (!response.ok) {
			const message =
				payload?.error ||
				payload?.message ||
				`Request failed with ${response.status}`;
			const err = new Error(message);
			err.status = response.status;
			err.payload = payload;
			throw err;
		}
		return payload;
	}

	async uploadFile(file) {
		if (!file) {
			return;
		}

		if (!this.activeConnectionId) {
			this.showError("Please select a destination database before uploading.");
			return;
		}

		const formData = new FormData();
		formData.append("file", file);
		formData.append("connection_id", this.activeConnectionId);

		this.disableControls(true);
		this.setProgressMessage("Uploading and analysing file...", "info", 0);

		const xhr = new XMLHttpRequest();
		xhr.open("POST", "/intelligent-import/api/upload-analyze/", true);
		xhr.setRequestHeader("X-CSRFToken", this.csrfToken);
		xhr.setRequestHeader("X-Requested-With", "XMLHttpRequest");

		xhr.upload.onprogress = (event) => {
			if (event.lengthComputable) {
				const percentage = Math.round((event.loaded / event.total) * 100);
				this.setProgressMessage(
					"Uploading and analysing file...",
					"info",
					percentage
				);
			}
		};

		xhr.onload = () => {
			this.disableControls(false);
			if (xhr.status >= 200 && xhr.status < 300) {
				try {
					const response = JSON.parse(xhr.responseText);
					this.handleAnalysisResponse(response);
					this.showSuccess("Analysis complete. Review the suggested mapping.");
					this.refreshSessions();
				} catch (error) {
					this.showError(error.message || "Failed to process server response.");
				}
			} else {
				try {
					const errorResponse = JSON.parse(xhr.responseText);
					if (errorResponse?.duplicate_session_id) {
						this.showError(errorResponse.message || "Duplicate file detected.");
						this.enterSession(errorResponse.duplicate_session_id);
					} else {
						this.showError(
							errorResponse.error || `Upload failed with status: ${xhr.status}`
						);
					}
				} catch (e) {
					this.showError(`Upload failed with status: ${xhr.status}`);
				}
			}
		};

		xhr.onerror = () => {
			this.disableControls(false);
			this.showError("An error occurred during the upload. Please try again.");
		};

		xhr.send(formData);
	}

	handleAnalysisResponse(response) {
		if (!response || response.success !== true) {
			this.showError(response?.error || "Unexpected analysis response.");
			return;
		}

		this.currentSession = response.session_id;
		this.updateSessionActionButtons();
		this.analysisResults = response.analysis_results || {};
		this.currentStatus = 'template_suggested';
		this.updateSessionActionButtons();
		this.suggestedMapping = this.analysisResults.suggested_mapping || {};
		this.targetColumns = response.analysis_results?.target_columns || {};

		// Handle column mapping
		this.columnMapping = response.analysis_results?.suggested_mapping
			? this.cloneMapping(response.analysis_results.suggested_mapping)
			: {};

		if (
			response.column_mapping &&
			Object.keys(response.column_mapping).length > 0
		) {
			this.columnMapping = this.cloneMapping(response.column_mapping);
		}

		this.templateOptions = response.template_options || this.templateOptions;
		this.detectedTemplateId = response.detected_template_id || null;
		this.detectedTemplateReason = response.detected_template_reason || null;
		this.selectedTemplateId =
			response.selected_template_id ||
			this.selectedTemplateId ||
			this.detectedTemplateId ||
			null;

		// Safely call rendering methods
		if (typeof this.renderTemplateOptions === "function") {
			this.renderTemplateOptions();
		}

		this.updateMappingEditState();

		if (typeof this.renderAnalysisSummary === "function") {
			this.renderAnalysisSummary();
		}

		if (typeof this.renderColumnMapping === "function") {
			this.renderColumnMapping();
		}

		this.goToStep("mapping");
		this.updateTemplateButtonsVisibility();
	}

	renderAnalysisSummary() {
		const container = document.getElementById("analysis-results");
		const details = document.getElementById("upload-details");
		if (!container || !details) {
			return;
		}

		const fileInfo = this.analysisResults.file_analysis || {};
		const suggestedTarget = this.analysisResults.suggested_target || {};

		const columnsList = (fileInfo.columns || [])
			.map((column) => `<li>${column}</li>`)
			.join("");
		const summaryLines = [];
		if (fileInfo.total_rows !== undefined) {
			summaryLines.push(`<li>Total rows: ${fileInfo.total_rows}</li>`);
		}
		if (fileInfo.total_columns !== undefined) {
			summaryLines.push(`<li>Total columns: ${fileInfo.total_columns}</li>`);
		}
		if (suggestedTarget.table_name) {
			const confidence = suggestedTarget.score
				? Math.round(suggestedTarget.score * 100)
				: null;
			const confidenceLabel =
				confidence !== null ? ` (confidence ${confidence}%)` : "";
			summaryLines.push(
				`<li>Suggested target table: <strong>${suggestedTarget.table_name}</strong>${confidenceLabel}</li>`
			);
		}

		const selectedTemplate = this.getTemplateById(this.selectedTemplateId);
		const detectedTemplate = this.getTemplateById(this.detectedTemplateId);
		if (selectedTemplate) {
			summaryLines.push(
				`<li>Report template: <strong>${selectedTemplate.name}</strong> (selected)</li>`
			);
		} else if (detectedTemplate) {
			const reason =
				this.detectedTemplateReason === "filename_pattern"
					? "filename pattern"
					: this.detectedTemplateReason === "column_similarity"
					? "column similarity"
					: "system analysis";
			summaryLines.push(
				`<li>Report template: <strong>${detectedTemplate.name}</strong> (auto-detected via ${reason})</li>`
			);
		} else if ((this.templateOptions || []).length > 0) {
			summaryLines.push("<li>No report template selected yet.</li>");
		}

		details.innerHTML = `
			<ul class="mb-2">
				${summaryLines.join("")}
			</ul>
			<div>
				<strong>Columns:</strong>
				<ul class="mb-0">${columnsList}</ul>
			</div>
		`;

		const targetTableNameEl = document.getElementById("target-table-name");
		if (targetTableNameEl) {
			targetTableNameEl.textContent =
				suggestedTarget.table_name || "Target table not identified";
		}

		container.style.display = "block";
	}

	cloneMapping(mapping) {
		const clone = {};
		Object.entries(mapping || {}).forEach(([source, details]) => {
			clone[source] = { ...details };
		});
		return clone;
	}

	// Helper: get columns from uploaded file
	getFileColumns() {
		return this.analysisResults?.file_analysis?.columns || [];
	}

	// Helper: normalize target columns into a list
	getTargetColumnsList() {
		const entries = Object.entries(this.targetColumns || {});
		if (entries.length > 0) {
			return entries.map(([name, metadata]) => ({
				name,
				data_type: metadata.data_type,
				nullable: metadata.nullable,
				is_primary_key: metadata.is_primary_key,
			}));
		}
		return [];
	}

	// Helper: read mapping selections from the UI table
	collectMappingFromUI() {
		if (!this.mappingTableContainer) {
			return {};
		}

		const updatedMapping = {};
		this.mappingTableContainer
			.querySelectorAll("tr[data-source-column]")
			.forEach((row) => {
				const sourceColumn = row.getAttribute("data-source-column");
				const select = row.querySelector(".target-field-select");
				const masterModelInput = row.querySelector(".master-model-input");
				const lookupFieldInput = row.querySelector(".lookup-field-input");

				const targetField = select?.value?.trim() || "";
				if (!targetField) {
					return;
				}

				const entry = { field: targetField };

				const original =
					this.columnMapping[sourceColumn] ||
					this.suggestedMapping[sourceColumn] ||
					{};
				if (original.confidence !== undefined) {
					entry.confidence = original.confidence;
				}

				const masterModel = masterModelInput?.value?.trim();
				if (masterModel) {
					entry.master_model = masterModel;
				}

				const lookupField = lookupFieldInput?.value?.trim();
				if (lookupField) {
					entry.lookup_field = lookupField;
				}

				updatedMapping[sourceColumn] = entry;
			});

		return updatedMapping;
	}

	renderColumnMapping() {
		if (!this.mappingTableContainer) {
			return;
		}

		const fileColumns = this.getFileColumns();
		const targetColumns = this.getTargetColumnsList();

		if (fileColumns.length === 0) {
			this.mappingTableContainer.innerHTML =
				'<div class="p-3 text-muted">No columns detected in the uploaded file.</div>';
			this.updateMappingEditState();
			return;
		}

		if (targetColumns.length === 0) {
			this.mappingTableContainer.innerHTML =
				'<div class="p-3 text-muted">Target table columns could not be loaded. Please check the database connection.</div>';
			this.updateMappingEditState();
			return;
		}

		const rowsHtml = fileColumns
			.map((sourceColumn) => {
				const mapping =
					this.columnMapping[sourceColumn] ||
					this.suggestedMapping[sourceColumn] ||
					{};
				const selectedField = mapping.field || "";
				const masterModel = mapping.master_model || "";
				const lookupField = mapping.lookup_field || "";
				const confidence =
					mapping.confidence !== undefined
						? Math.round(mapping.confidence * 100)
						: null;
				const confidenceBadge =
					confidence !== null
						? `<span class="badge bg-info ms-2">Confidence ${confidence}%</span>`
						: "";

				const options = [
					`<option value="">-- Select field --</option>`,
					...targetColumns.map((target) => {
						const pkBadge = target.is_primary_key ? " (PK)" : "";
						const dataType = target.data_type ? ` [${target.data_type}]` : "";
						const nullable = target.nullable ? "" : " *";
						const label = `${target.name}${dataType}${pkBadge}${nullable}`;
						const selected = target.name === selectedField ? "selected" : "";
						return `<option value="${target.name}" ${selected}>${label}</option>`;
					}),
				].join("");

				const sampleValues = (
					this.analysisResults?.suggested_mapping?.[sourceColumn]
						?.sample_values || []
				)
					.slice(0, 5)
					.map(
						(value) =>
							`<span class="badge bg-light text-dark me-1">${value}</span>`
					)
					.join("");

				return `
					<tr data-source-column="${sourceColumn}">
						<td><strong>${sourceColumn}</strong>${confidenceBadge}<div class="text-muted small">${sampleValues}</div></td>
						<td>
							<select class="form-select form-select-sm target-field-select">${options}</select>
						</td>
						<td>
							<input type="text" class="form-control form-control-sm master-model-input" placeholder="App.Model" value="${masterModel}">
							<small class="text-muted">Optional master data model (e.g., <code>mis_app.Buyer</code>)</small>
						</td>
						<td>
							<input type="text" class="form-control form-control-sm lookup-field-input" placeholder="name" value="${lookupField}">
							<small class="text-muted">Lookup field (default <code>name</code>)</small>
						</td>
					</tr>
				`;
			})
			.join("");

		this.mappingTableContainer.innerHTML = `
			<div class="table-responsive">
				<table class="table table-sm table-striped mb-0">
					<thead>
						<tr>
							<th>File Column</th>
							<th>Target Field</th>
							<th>Master Data Model</th>
							<th>Lookup Field</th>
						</tr>
					</thead>
					<tbody>
						${rowsHtml}
					</tbody>
				</table>
			</div>
		`;

		this.updateMappingEditState();
	}

	async persistMapping() {
		if (!this.currentSession) {
			this.showError("No active session. Upload a file first.");
			return;
		}

		if (!this.canEditMapping) {
			this.showError("You do not have permission to edit column mappings.");
			return;
		}

		const mapping = this.collectMappingFromUI();
		if (Object.keys(mapping).length === 0) {
			this.showError("Map at least one column before saving.");
			return;
		}

		this.disableControls(true);
		this.setProgressMessage("Saving column mapping...", "info", true);

		try {
			await this.fetchJson("/intelligent-import/api/define-mapping/", {
				method: "POST",
				body: JSON.stringify({
					session_id: this.currentSession,
					column_mapping: mapping,
				}),
			});

			this.columnMapping = mapping;
			this.showSuccess("Mapping saved. Validating the data...");
			await this.validateData();
		} catch (error) {
			this.showError(error.message || "Failed to save mapping.");
		} finally {
			this.disableControls(false);
		}
	}

	async validateData() {
		if (!this.currentSession) {
			this.showError("No active session. Upload a file first.");
			return;
		}

		this.setProgressMessage("Validating data...", "info", true);

		try {
			const response = await this.fetchJson(
				"/intelligent-import/api/validate-preview-data/",
				{
					method: "POST",
					body: JSON.stringify({
						session_id: this.currentSession,
					}),
				}
			);

			this.displayValidationResults(response);
			this.goToStep("validate");
			this.showSuccess(
				"Validation complete. Review the results before importing."
			);
			this.refreshSessions();
		} catch (error) {
			this.showError(error.message || "Validation failed.");
		}
	}

	displayValidationResults(result) {
		if (!result) {
			return;
		}

		const validation = result.validation_results || {};
		const errors = validation.errors || [];
		const warnings = validation.warnings || [];

		if (this.validationContainer) {
			const errorsHtml = errors
				.map((err) => `<li><strong>${err.column}:</strong> ${err.issue}</li>`)
				.join("");
			const warningsHtml = warnings
				.map(
					(warn) => `<li><strong>${warn.column}:</strong> ${warn.issue}</li>`
				)
				.join("");

			this.validationContainer.innerHTML = `
				<div class="alert alert-${errors.length ? "danger" : "success"}">
					${
						errors.length
							? `${errors.length} issue(s) detected`
							: "No blocking errors detected"
					}
				</div>
				${
					warnings.length
						? `<div class="alert alert-warning">Warnings:<ul>${warningsHtml}</ul></div>`
						: ""
				}
				${
					errors.length
						? `<div class="alert alert-danger">Errors:<ul>${errorsHtml}</ul></div>`
						: ""
				}
			`;
		}

		if (this.masterDataLink) {
			const masterWarning = warnings.find(
				(warn) =>
					typeof warn.issue === "string" &&
					warn.issue.toLowerCase().includes("master data")
			);
			if (masterWarning) {
				this.masterDataLink.innerHTML = `
					<div class="alert alert-info">
						Some master data values require approval.
						<a href="/intelligent-import/session/${this.currentSession}/approve-master-data/" target="_blank" rel="noopener">
							Review candidates
						</a>
					</div>
				`;
			} else {
				this.masterDataLink.innerHTML = "";
			}
		}

		this.renderPreviewTable(result.preview_data?.sample_data || []);
	}

	renderPreviewTable(rows) {
		if (!this.previewTableHead || !this.previewTableBody) {
			return;
		}

		this.previewTableHead.innerHTML = "";
		this.previewTableBody.innerHTML = "";

		if (!rows || rows.length === 0) {
			this.previewTableHead.innerHTML =
				"<tr><th>No preview data available</th></tr>";
			return;
		}

		const columns = Object.keys(rows[0]);
		const headRow = document.createElement("tr");
		columns.forEach((column) => {
			const th = document.createElement("th");
			th.textContent = column;
			headRow.appendChild(th);
		});
		this.previewTableHead.appendChild(headRow);

		rows.forEach((row) => {
			const tr = document.createElement("tr");
			columns.forEach((column) => {
				const td = document.createElement("td");
				const value = row[column];
				td.textContent = value === null || value === undefined ? "" : value;
				tr.appendChild(td);
			});
			this.previewTableBody.appendChild(tr);
		});
	}

	async executeImport() {
		if (!this.currentSession) {
			this.showError("No active session to import.");
			return;
		}

		this.disableControls(true);
		this.setProgressMessage("Executing import...", "info", true);

		try {
			const response = await this.fetchJson(
				"/intelligent-import/api/approve-import/",
				{
					method: "POST",
					body: JSON.stringify({
						session_id: this.currentSession,
						comments: "",
					}),
				}
			);

			if (response.success) {
				const count = response.import_results?.imported_count || 0;
				this.showSuccess(
					`Import completed successfully. ${count} row(s) imported.`
				);
				this.goToStep("done");
			} else {
				this.showError(response.import_results?.error || "Import failed.");
			}

			this.refreshSessions();
		} catch (error) {
			this.showError(error.message || "Import failed.");
		} finally {
			this.disableControls(false);
		}
	}

	async cancelCurrentSession() {
		if (!this.currentSession) {
			this.showError("No active session to cancel.");
			return;
		}

		try {
			const response = await this.fetchJson(
				`/intelligent-import/api/session/${this.currentSession}/cancel/`,
				{
					method: "POST",
					body: JSON.stringify({}),
				}
			);
			const message = response?.message || "Session cancelled.";
			this.showSuccess(message);
			this.resetState();
			this.refreshSessions();
		} catch (error) {
			const msg = String(error?.message || error || "");
			if (/already cancelled/i.test(msg) || /cannot be cancelled.*Cancelled/i.test(msg)) {
				this.showSuccess("Session already cancelled.");
				this.resetState();
				this.refreshSessions();
				return;
			}
			this.showError(msg || "Failed to cancel session.");
			this.refreshSessions();
		}
	}

	async deleteCurrentSession() {
		if (!this.currentSession) {
			this.showError("No active session to delete.");
			return;
		}

		if (typeof window.confirm === "function") {
			const confirmed = window.confirm(
				"This will permanently delete the session and its progress. Continue?"
			);
			if (!confirmed) {
				return;
			}
		}

		try {
			const response = await this.fetchJson(
				`/intelligent-import/api/session/${this.currentSession}/delete/`,
				{
					method: "POST",
					body: JSON.stringify({}),
				}
			);
			const message = response?.message || "Session deleted.";
			this.showSuccess(message);
			this.resetState();
			this.refreshSessions();
		} catch (error) {
			const msg = String(error?.message || error || "");
			const isStateError = /Cannot delete a session/i.test(msg);
			if (isStateError) {
				const proceed = typeof window.confirm === "function"
					? window.confirm(
						"This session cannot be deleted in its current state.\n\nCancel the session and delete it?"
					)
					: true;
				if (proceed) {
					// Try to cancel first; ignore if it's already cancelled
					try {
						await this.fetchJson(
							`/intelligent-import/api/session/${this.currentSession}/cancel/`,
							{ method: "POST", body: JSON.stringify({}) }
						);
					} catch (err2) {
						const em = String(err2?.message || err2 || "");
						if (!(/already cancelled/i.test(em) || /cannot be cancelled.*Cancelled/i.test(em))) {
							this.showError(em || "Failed to cancel session before delete.");
							this.refreshSessions();
							return;
						}
					}
					const delResp = await this.fetchJson(
						`/intelligent-import/api/session/${this.currentSession}/delete/`,
						{ method: "POST", body: JSON.stringify({}) }
					);
					const message = delResp?.message || "Session cancelled and deleted.";
					this.showSuccess(message);
					this.resetState();
					this.refreshSessions();
					return;
				}
			}
			this.showError(msg || "Failed to delete session.");
			this.refreshSessions();
		}
	}

	resetState() {
		this.currentSession = null;
		this.analysisResults = {};
		this.targetColumns = {};
		this.columnMapping = {};
		this.suggestedMapping = {};
		this.templateOptions = [];
		this.selectedTemplateId = null;
		this.detectedTemplateId = null;
		this.detectedTemplateReason = null;
		if (this.validationContainer) {
			this.validationContainer.innerHTML = "";
		}
		if (this.masterDataLink) {
			this.masterDataLink.innerHTML = "";
		}
		if (this.previewTableHead) {
			this.previewTableHead.innerHTML = "";
		}
		if (this.previewTableBody) {
			this.previewTableBody.innerHTML = "";
		}
		if (this.mappingTableContainer) {
			this.mappingTableContainer.innerHTML =
				'<div class="p-3 text-muted">Mapping will appear after analysis.</div>';
		}
		this.renderTemplateOptions();
		this.updateMappingEditState();
		this.updateSessionActionButtons();
		document
			.getElementById("analysis-results")
			?.setAttribute("style", "display:none;");
		this.goToStep("upload");
		this.clearProgressMessage();
	}

	async refreshSessions() {
		try {
			const response = await this.fetchJson(
				"/intelligent-import/api/sessions/"
			);
			this.renderSessions(response.sessions || []);
		} catch (error) {
			console.warn("Failed to refresh sessions:", error);
		}
	}

	renderSessions(sessions) {
		if (!this.recentSessionsContainer) {
			return;
		}

		if (!sessions || !sessions.length) {
			this.recentSessionsContainer.innerHTML =
				'<p class="text-muted">No recent sessions.</p>';
			return;
		}

		const items = sessions
			.map((session) => {
				const status = session.status || "unknown";
				const created = session.created_at
					? new Date(session.created_at).toLocaleString()
					: "Unknown date";

				return `
                <div class="border rounded p-2 mb-2 session-card" data-session-id="${session.id}">
                    <div class="d-flex justify-content-between align-items-center">
                        <div>
                            <div class="fw-semibold text-truncate" style="max-width: 200px;">${session.original_filename}</div>
                            <div class="text-muted small">${created}</div>
                        </div>
                        <span class="badge bg-secondary text-uppercase">${status}</span>
                    </div>
                </div>
            `;
			})
			.join("");

		this.recentSessionsContainer.innerHTML = items;
	}

	async enterSession(sessionId) {
		try {
			const response = await this.fetchJson(
				`/intelligent-import/api/session/${sessionId}/enter/`
			);

			if (response.success) {
				this.loadSessionState(response);
				this.showSuccess("Session loaded successfully.");
			} else {
				this.showError(response.error || "Failed to load session");
			}
		} catch (error) {
			this.showError(error.message || "Failed to load session.");
			this.refreshSessions();
		}
	}

	loadSessionState(payload) {
		if (!payload || payload.success !== true) {
			return;
		}

		this.currentSession = payload.session_id;
		this.currentStatus = payload.status || this.currentStatus || null;
		this.analysisResults = payload.analysis_results || {};
		if (
			(!this.analysisResults ||
				Object.keys(this.analysisResults).length === 0) &&
			payload &&
			(payload.columns || payload.headers)
		) {
			this.analysisResults = {
				file_analysis: { columns: payload.headers || payload.columns || [] },
				suggested_target: payload.suggested_target || null,
			};
		}
		this.suggestedMapping = payload.suggested_mapping || {};
		this.columnMapping = payload.column_mapping || {};
		this.targetColumns =
			payload.target_columns || this.analysisResults.target_columns || {};
		this.templateOptions = payload.template_options || this.templateOptions;
		this.selectedTemplateId =
			payload.selected_template_id || this.selectedTemplateId || null;
		this.detectedTemplateId =
			payload.detected_template_id || this.detectedTemplateId || null;
		this.detectedTemplateReason =
			payload.detected_template_reason || this.detectedTemplateReason || null;

		this.updateSessionActionButtons();
		this.renderTemplateOptions();
		this.updateMappingEditState();

		this.renderAnalysisSummary();
		this.renderColumnMapping();

		if (
			payload.validation_results &&
			Object.keys(payload.validation_results).length > 0
		) {
			this.displayValidationResults({
				validation_results: payload.validation_results,
				preview_data: payload.preview_data,
			});
		}

		this.goToStep(payload.step || "upload");
		this.refreshSessions();
		this.updateTemplateButtonsVisibility(true);
	}
}
