import { expect, test, type Page } from "@playwright/test";

const token = process.env.REFERENCE_ADMIN_TOKEN;
test.skip(
  !token,
  "Start the app and Playwright with the same disposable reviewer key.",
);
test.setTimeout(90_000);
const responsive = async (page: Page) =>
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= window.innerWidth,
    ),
  ).toBe(true);

test("reviewer sees the map, filters, address evidence and audit log", async ({
  page,
}) => {
  const failures: string[] = [];
  page.on("pageerror", (e) => failures.push(e.message));
  await page.goto("/admin");
  const field = page.getByLabel("Chave de revisão");
  await field.fill("wrong");
  await page.getByRole("button", { name: "Acessar acervo" }).click();
  await expect(page.getByText("Chave de revisão inválida.")).toBeVisible();
  await field.fill(token!);
  const tile = page.waitForResponse(
    (res) => res.url().includes("/reference/tiles/") && res.status() === 200,
  );
  await page.getByRole("button", { name: "Acessar acervo" }).click();
  await expect(
    page.getByRole("heading", { name: "Cobertura do acervo" }),
  ).toBeVisible({ timeout: 20000 });
  await tile;
  await expect(page.getByLabel("Enquadrar edifícios")).toBeVisible({
    timeout: 30000,
  });
  await expect(page.locator(".atlas-status")).toHaveCount(0);
  await expect(page.locator(".area-rows button")).toHaveCount(5);
  await responsive(page);
  await page.getByRole("button", { name: "Filtros" }).click();
  await page.locator('select[name="zone"]').selectOption("inside");
  await page.locator('select[name="status"]').selectOption("verified");
  const filtered = page.waitForResponse(
    (res) =>
      res.url().includes("/reference/map?") &&
      res.url().includes("status=verified"),
  );
  await page.getByRole("button", { name: "Aplicar" }).click();
  const points = (await (await filtered).json()).points;
  expect(points.length).toBeGreaterThan(0);
  expect(points.every((pt: unknown[]) => pt[3] === "verified")).toBeTruthy();
  await page.getByText("Ver lista", { exact: true }).click();
  const row = page.locator(".building-row").first();
  await expect(row).toContainText("Verificado");
  await row.click();
  await expect(page.getByText("Histórico de verificação")).toBeVisible();
  await expect(
    page.getByRole("heading", { name: "Evidências e fontes" }),
  ).toBeVisible();
  await expect(page.locator("#gallery")).toBeVisible();
  await expect(page.locator(".atlas-status")).toHaveCount(0, {
    timeout: 25000,
  });
  await page.getByRole("button", { name: "Corrigir dados" }).click();
  await expect(page.locator(".admin-modal")).toBeVisible();
  await page.getByLabel("Fechar", { exact: true }).click();
  await responsive(page);
  await page.getByRole("button", { name: "Revisão", exact: true }).click();
  await expect(page.locator(".review-tag").first()).toBeVisible();
  await page.getByRole("button", { name: "Sair" }).click();
  await expect(field).toBeVisible();
  expect(
    (await page.request.get("/api/v1/reference/coverage")).status(),
  ).toEqual(401);
  expect(failures).toEqual([]);
});

test("browse streets and abstain when the visual catalog has no matching photos", async ({
  page,
}) => {
  await page.request.post("/api/v1/reference/session", { data: { token } });
  await page.goto("/admin");
  const street = page.locator(".street-box button.street-line").first();
  await expect(street).toBeVisible({ timeout: 20000 });
  const download = page.waitForEvent("download");
  await page
    .getByRole("link", { name: "Baixar todas as vias em JSON", exact: true })
    .click();
  expect((await download).suggestedFilename()).toBe(
    "streets-br-sp-3550308.json",
  );
  const label = await street.locator("span").first().innerText();
  await page.getByLabel("Buscar logradouro").fill(label);
  await street.click();
  await expect(page.locator(".segments summary").first()).toContainText(label);
  await page.getByRole("button", { name: "Busca visual", exact: true }).click();
  await page.getByLabel("Comparar com").selectOption("architectural_render");
  // Deliberately synthetic pixels. They must never become a reference.
  const data = await page.evaluate(() => {
    const c = document.createElement("canvas");
    c.width = 320;
    c.height = 260;
    const ctx = c.getContext("2d")!;
    ctx.fillStyle = "#087757";
    ctx.fillRect(0, 0, 320, 260);
    return c.toDataURL().split(",")[1];
  });
  await page.getByLabel("Escolher fotos").setInputFiles({
    name: "test.png",
    mimeType: "image/png",
    buffer: Buffer.from(data, "base64"),
  });
  await page.getByRole("button", { name: "Comparar fotos" }).click();
  await expect(
    page.getByText("Evidência insuficiente", { exact: true }),
  ).toBeVisible({ timeout: 25000 });
  await responsive(page);
});
