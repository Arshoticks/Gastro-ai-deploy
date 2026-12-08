"use client";
import MenuCatalog from "../../components/MenuCatalog";
import { demoMenu } from "../../lib/menu";
import { useLanguage } from "../../lib/i18n";
export default function DemoMenu() {
  const { t } = useLanguage();
  return <main style={{maxWidth:1200,margin:"0 auto",padding:20}}>
    <p><a href="/menu">← {t("View live menu")}</a></p><MenuCatalog items={demoMenu} demo/>
  </main>;
}
