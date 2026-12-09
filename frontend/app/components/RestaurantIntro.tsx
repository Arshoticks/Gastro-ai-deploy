import "./restaurant-intro.css";

export default function RestaurantIntro() {
  return (
    <section className="restaurant-intro" aria-labelledby="restaurant-intro-title">
      <div className="restaurant-intro-photos" aria-label="Интерьер ресторана и блюдо">
        <div className="restaurant-intro-photo restaurant-intro-interior" role="img" aria-label="Уютный интерьер ресторана" />
        <div className="restaurant-intro-photo restaurant-intro-food" role="img" aria-label="Блюдо с овощами" />
      </div>
      <div className="restaurant-intro-content">
        <h2 id="restaurant-intro-title">Gastro AI — твоё решение</h2>
        <p>Мы создаём атмосферу живого ужина, где вкус, сервис и эмоции собираются в одном вечере.</p>
        <blockquote>Вкус — это не просто то, что мы пробуем. Это то, что мы запоминаем.</blockquote>
        <div className="restaurant-intro-contact-row">
          <a className="restaurant-intro-card" href="tel:+77078573944"><span>Телефон</span><strong>87078573944</strong></a>
          <a className="restaurant-intro-card" href="mailto:arshat12aaa@gmail.com"><span>Email или телефон</span><strong>arshat12aaa@gmail.com</strong></a>
        </div>
        <div className="restaurant-intro-info-row">
          <div className="restaurant-intro-card"><span>⌂ &nbsp; Адрес</span><strong>Алматы, улица<br />Толе би 59</strong></div>
          <div className="restaurant-intro-card"><span>◷ &nbsp; Часы работы</span><strong>Ежедневно,<br />12:00 — 23:30</strong></div>
          <div className="restaurant-intro-card"><span>✦ &nbsp; Сервис</span><strong>VIP ужины,<br />кейтеринг,<br />корнер-столики</strong></div>
        </div>
      </div>
    </section>
  );
}
