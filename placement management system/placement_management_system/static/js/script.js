/**
 * Placement Management System — Client-side Interactivity
 * - Responsive mobile sidebar toggle
 * - Live table search & filtering across all dashboards
 * - Client-side form validation feedback
 * - Demo credential quick-fill on Login page
 * - Admin Add-User dynamic role field toggle
 */

document.addEventListener("DOMContentLoaded", () => {
  // 1. Mobile Sidebar Toggle
  const sidebar = document.getElementById("dashboardSidebar");
  const toggleBtn = document.getElementById("sidebarToggleBtn");
  const backdrop = document.getElementById("sidebarBackdrop");

  if (sidebar && toggleBtn && backdrop) {
    const closeSidebar = () => {
      sidebar.classList.remove("open");
      backdrop.classList.remove("show");
    };
    toggleBtn.addEventListener("click", () => {
      sidebar.classList.toggle("open");
      backdrop.classList.toggle("show");
    });
    backdrop.addEventListener("click", closeSidebar);
  }

  // 2. Dynamic Searchable Tables (data-table-search="targetTableId")
  document.querySelectorAll("[data-table-search]").forEach((input) => {
    const tableId = input.getAttribute("data-table-search");
    const table = document.getElementById(tableId);
    if (!table) return;

    input.addEventListener("input", () => {
      const query = input.value.trim().toLowerCase();
      const rows = table.querySelectorAll("tbody tr");
      let visibleCount = 0;

      rows.forEach((row) => {
        if (row.classList.contains("no-filter-row")) return;
        const text = row.textContent.toLowerCase();
        const matches = text.includes(query);
        row.style.display = matches ? "" : "none";
        if (matches) visibleCount++;
      });

      const emptyRow = table.querySelector("tbody tr.search-empty-row");
      if (emptyRow) {
        emptyRow.style.display = visibleCount === 0 ? "" : "none";
      }
    });
  });

  // 3. Dynamic Job Card Filter on Student Jobs Page
  const jobCardSearch = document.getElementById("jobCardSearch");
  const eligibilityFilter = document.getElementById("eligibilityFilter");
  if (jobCardSearch || eligibilityFilter) {
    const filterCards = () => {
      const q = (jobCardSearch ? jobCardSearch.value : "").trim().toLowerCase();
      const elig = eligibilityFilter ? eligibilityFilter.value : "all";
      const cards = document.querySelectorAll(".job-card-item");
      let shown = 0;

      cards.forEach((card) => {
        const text = card.textContent.toLowerCase();
        const isElig = card.getAttribute("data-eligible") === "true";
        const matchesText = text.includes(q);
        const matchesElig =
          elig === "all" ||
          (elig === "eligible" && isElig) ||
          (elig === "ineligible" && !isElig);

        const visible = matchesText && matchesElig;
        card.style.display = visible ? "" : "none";
        if (visible) shown++;
      });

      const emptyState = document.getElementById("jobCardsEmptyState");
      if (emptyState) {
        emptyState.style.display = shown === 0 ? "block" : "none";
      }
    };

    if (jobCardSearch) jobCardSearch.addEventListener("input", filterCards);
    if (eligibilityFilter) eligibilityFilter.addEventListener("change", filterCards);
  }

  // 4. Demo Credential Quick-Fill on Login Page
  document.querySelectorAll("[data-demo-email]").forEach((row) => {
    row.addEventListener("click", () => {
      const emailInput = document.getElementById("loginEmail");
      const pwdInput = document.getElementById("loginPassword");
      if (emailInput && pwdInput) {
        emailInput.value = row.getAttribute("data-demo-email");
        pwdInput.value = row.getAttribute("data-demo-password");
        emailInput.focus();
      }
    });
  });

  // 5. Bootstrap Client-Side Validation
  document.querySelectorAll(".needs-validation").forEach((form) => {
    form.addEventListener(
      "submit",
      (event) => {
        if (!form.checkValidity()) {
          event.preventDefault();
          event.stopPropagation();
        }
        form.classList.add("was-validated");
      },
      false
    );
  });

  // 6. Registration Confirm Password Validation
  const regPassword = document.getElementById("regPassword");
  const regConfirm = document.getElementById("regConfirmPassword");
  if (regPassword && regConfirm) {
    const checkMatch = () => {
      if (regConfirm.value && regPassword.value !== regConfirm.value) {
        regConfirm.setCustomValidity("Passwords do not match");
      } else {
        regConfirm.setCustomValidity("");
      }
    };
    regPassword.addEventListener("input", checkMatch);
    regConfirm.addEventListener("input", checkMatch);
  }

  // 7. Admin Add-User Role Specific Fields Toggle
  const adminRoleSelect = document.getElementById("adminNewUserRole");
  if (adminRoleSelect) {
    const studentFields = document.getElementById("adminStudentFields");
    const companyFields = document.getElementById("adminCompanyFields");
    const updateRoleFields = () => {
      const role = adminRoleSelect.value;
      if (studentFields) studentFields.style.display = role === "student" ? "block" : "none";
      if (companyFields) companyFields.style.display = role === "company" ? "block" : "none";
    };
    adminRoleSelect.addEventListener("change", updateRoleFields);
    updateRoleFields();
  }

  // 8. Auto-dismiss non-critical alerts after 6 seconds
  document.querySelectorAll(".alert.auto-dismiss").forEach((alertEl) => {
    setTimeout(() => {
      const bsAlert = bootstrap.Alert.getOrCreateInstance(alertEl);
      if (bsAlert) bsAlert.close();
    }, 6000);
  });
});
