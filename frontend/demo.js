const products = [
  {id:'NS-014',name:'Terra vazo',category:'home',categoryName:'Ev',price:1240,stock:12,shape:'shape-vase',description:'Yerel atölyede elde şekillendirilen mat seramik vazo.'},
  {id:'NS-022',name:'Halo masa lambası',category:'lighting',categoryName:'Aydınlatma',price:2980,stock:0,shape:'shape-lamp',description:'Sıcak ışık veren opal cam ve fırçalanmış metal masa lambası.'},
  {id:'NS-031',name:'Haven keten örtü',category:'textile',categoryName:'Tekstil',price:1860,stock:8,shape:'shape-textile',description:'Yumuşak dokulu, doğal keten karışımlı çok amaçlı örtü.'}
];
const price = value => new Intl.NumberFormat('tr-TR',{style:'currency',currency:'TRY',maximumFractionDigits:0}).format(value);
function makeCard(product,index) {
  const button=document.createElement('button'); button.type='button'; button.className='product-card'; button.dataset.product=product.id;
  button.setAttribute('aria-label',`${product.name}, ${price(product.price)} ürün detayını aç`);
  button.innerHTML=`<div class="product-art alt-${index%4}"><div class="product-shape ${product.shape}"></div></div><div class="product-meta"><div><h3>${product.name}</h3><small>${product.categoryName} · ${product.stock ? 'Stokta' : 'Tükendi'}</small></div><span class="product-price">${price(product.price)}</span></div>`;
  button.addEventListener('click',()=>showProduct(product)); return button;
}
function renderFeatured() {
  const target=document.querySelector('#featured-products'); if(!target)return;
  products.forEach((product,index)=>target.append(makeCard(product,index)));
}
function renderCatalog() {
  const target=document.querySelector('#catalog-products'); if(!target)return;
  const query=(document.querySelector('#productSearch')?.value||'').trim().toLocaleLowerCase('tr-TR');
  const category=document.querySelector('#category-filter')?.value||'all';
  const inStock=document.querySelector('#stock-filter')?.checked||false;
  const sort=document.querySelector('#sort-select')?.value||'featured';
  let visible=products.filter(product=>(category==='all'||product.category===category)&&(!inStock||product.stock>0)&&(!query||`${product.name} ${product.categoryName}`.toLocaleLowerCase('tr-TR').includes(query)));
  if(sort==='low') visible=[...visible].sort((a,b)=>a.price-b.price);
  if(sort==='high') visible=[...visible].sort((a,b)=>b.price-a.price);
  target.replaceChildren(...visible.map((product,index)=>makeCard(product,index)));
  const count=document.querySelector('#result-count'); if(count) count.textContent=`${visible.length} ürün gösteriliyor`;
}
function showProduct(product) {
  const modal=document.querySelector('#product-modal'); if(!modal)return;
  document.querySelector('#modal-title').textContent=product.name;
  document.querySelector('#modal-description').textContent=`${product.description} Fiyat: ${price(product.price)}.`;
  modal.hidden=false; document.querySelector('#modal-close').focus();
}
function closeModal(){const modal=document.querySelector('#product-modal');if(modal)modal.hidden=true;}
renderFeatured(); renderCatalog();
['productSearch','category-filter','stock-filter','sort-select'].forEach(id=>document.querySelector(`#${id}`)?.addEventListener('input',renderCatalog));
document.querySelector('#modal-close')?.addEventListener('click',closeModal);
document.querySelector('#modal-done')?.addEventListener('click',closeModal);
document.querySelector('#product-modal')?.addEventListener('click',event=>{if(event.target.id==='product-modal')closeModal();});
document.querySelector('#contact-form')?.addEventListener('submit',event=>{event.preventDefault();document.querySelector('#form-feedback').textContent='Demo formu gönderilmedi; alanlar tarayıcı tarafından doğrulandı.';});
