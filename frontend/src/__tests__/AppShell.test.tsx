import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AppShell } from "../components/AppShell";
import type { Company } from "../types/api";

const BETA_BANNER_TEXT =
  "MODO PRUEBA — Los comprobantes emitidos aquí van a SUNAT Beta y NO tienen validez tributaria.";

const betaCompany: Company = {
  id: "comp-beta",
  ruc: "20000000001",
  legal_name: "INVERSIONES HYCA C & H S.A.C.",
  trade_name: "COMERCIAL PIERO (BETA)",
  ubigeo: "150142",
  address: "AV. EL SOL 1450",
  department: "LIMA",
  province: "LIMA",
  district: "VILLA EL SALVADOR",
  address_type_code: "0000",
  sunat_env: "beta",
  sol_user: "MODDATOS",
  is_active: true,
};

const prodCompany: Company = {
  ...betaCompany,
  id: "comp-prod",
  ruc: "20123456789",
  trade_name: "COMERCIAL PIERO",
  sunat_env: "prod",
  sol_user: "SOLIAAPI",
};

describe("AppShell SUNAT Beta banner", () => {
  it("renders the amber MODO PRUEBA banner when selected company sunat_env is beta and hides it for prod", () => {
    const { rerender } = render(
      <AppShell
        activeTab="emit"
        onSelectTab={vi.fn()}
        companies={[betaCompany, prodCompany]}
        selectedCompanyId={betaCompany.id}
        onSelectCompany={vi.fn()}
        onSignOut={vi.fn()}
      >
        <div>Contenido</div>
      </AppShell>
    );

    expect(screen.getByRole("status")).toHaveTextContent(BETA_BANNER_TEXT);

    rerender(
      <AppShell
        activeTab="emit"
        onSelectTab={vi.fn()}
        companies={[betaCompany, prodCompany]}
        selectedCompanyId={prodCompany.id}
        onSelectCompany={vi.fn()}
        onSignOut={vi.fn()}
      >
        <div>Contenido</div>
      </AppShell>
    );

    expect(screen.queryByText(BETA_BANNER_TEXT)).not.toBeInTheDocument();
  });
});
