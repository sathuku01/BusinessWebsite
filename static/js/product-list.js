  // Hero animation: play once per page load when the hero is visible from center.
  (function () {
    const hero = document.getElementById('productHero');
    if (!hero) return;
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reducedMotion || !('IntersectionObserver' in window)) {
      hero.classList.add('is-playing');
      return;
    }
    const observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (entry.isIntersecting) {
          hero.classList.add('is-playing');
          observer.disconnect();
        }
      });
    }, { threshold: 0.5 });
    observer.observe(hero);
  })();

  // Swipeable gallery functionality
  document.querySelectorAll('.product-gallery').forEach(gallery => {
    let currentIndex = 0;
    const images = gallery.querySelectorAll('.gallery-image');
    const dots = gallery.querySelectorAll('.dot');
    const controls = gallery.querySelector('.gallery-controls');
    
    function showImage(index) {
      images.forEach((img, i) => img.classList.toggle('hidden', i !== index));
      dots.forEach((dot, i) => dot.classList.toggle('active', i === index));
      currentIndex = index;
      gallery.dataset.current = index;
    }
    
    function nextImage() {
      const imgs = gallery.querySelectorAll('.gallery-image');
      let idx = parseInt(gallery.dataset.current || 0);
      idx = (idx + 1) % imgs.length;
      showImage(idx);
    }
    
    function prevImage() {
      const imgs = gallery.querySelectorAll('.gallery-image');
      let idx = parseInt(gallery.dataset.current || 0);
      idx = (idx - 1 + imgs.length) % imgs.length;
      showImage(idx);
    }
    
    function goToImage(idx) {
      showImage(idx);
    }
    
    // Event delegation for gallery controls
    if (controls) {
      controls.addEventListener('click', (e) => {
        const btn = e.target.closest('.gallery-nav');
        const dot = e.target.closest('.dot');
        
        if (btn) {
          const action = btn.dataset.action;
          if (action === 'next') nextImage();
          else if (action === 'prev') prevImage();
        } else if (dot) {
          const idx = parseInt(dot.dataset.index, 10);
          if (!isNaN(idx)) goToImage(idx);
        }
      });
      
      // Keyboard navigation for gallery controls
      controls.addEventListener('keydown', (e) => {
        const btn = e.target.closest('.gallery-nav');
        const dot = e.target.closest('.dot');
        
        if (btn || dot) {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            if (btn) {
              const action = btn.dataset.action;
              if (action === 'next') nextImage();
              else if (action === 'prev') prevImage();
            } else if (dot) {
              const idx = parseInt(dot.dataset.index, 10);
              if (!isNaN(idx)) goToImage(idx);
            }
          }
        }
        
        // Arrow key navigation
        if (e.key === 'ArrowRight') {
          e.preventDefault();
          nextImage();
        } else if (e.key === 'ArrowLeft') {
          e.preventDefault();
          prevImage();
        }
      });
    }
    
    // Make gallery controls focusable for keyboard access
    if (controls) {
      controls.querySelectorAll('.gallery-nav, .dot').forEach(el => {
        el.setAttribute('tabindex', '0');
        el.setAttribute('role', 'button');
        el.setAttribute('aria-label', el.classList.contains('prev-btn') ? 'Previous image' : 
                                    el.classList.contains('next-btn') ? 'Next image' : 
                                    `Go to image ${parseInt(el.dataset.index, 10) + 1}`);
      });
    }
    
    // Touch swipe support
    let startX = 0;
    gallery.addEventListener('touchstart', e => { startX = e.touches[0].clientX; });
    gallery.addEventListener('touchend', e => {
      const endX = e.changedTouches[0].clientX;
      const diff = startX - endX;
      if (Math.abs(diff) > 50) {
        diff > 0 ? nextImage() : prevImage();
      }
    });
  });
  
// Existing filter functions...
   const searchInput = document.getElementById('productSearch');
   const categoryFilter = document.getElementById('categoryFilter');
   const brandFilter = document.getElementById('brandFilter');
   const stockFilter = document.getElementById('stockFilter');
   const minPriceInput = document.querySelector('input[name="min_price"]');
   const maxPriceInput = document.querySelector('input[name="max_price"]');
   const items = document.querySelectorAll('.product-item');
   const countEl = document.getElementById('productCount');
   const totalCount = parseInt(countEl.textContent, 10) || 0;

   function filterProducts() {
     const q = searchInput.value.toLowerCase();
     const cat = categoryFilter.value;
     const brand = brandFilter.value;
     const stock = stockFilter.value;
     let visible = 0;
     
     items.forEach(item => {
       const nameMatch = item.dataset.name.includes(q);
       const stockStatus = item.dataset.stockStatus;
       const stockMatch = stock === 'all'
         || (stock === 'instock' && stockStatus === 'instock')
         || (stock === 'outofstock' && stockStatus === 'outofstock');
       
       const catMatch = !cat || item.dataset.category === cat;
       const brandMatch = !brand || item.dataset.brand === brand;
       
       const show = nameMatch && stockMatch && catMatch && brandMatch;
       item.style.display = show ? '' : 'none';
       if (show) visible++;
     });
     countEl.textContent = visible === items.length ? totalCount : visible + ' / ' + totalCount;
   }
   
   function applyUrlFilters() {
     const params = new URLSearchParams();
     if (searchInput.value) params.set('q', searchInput.value);
     if (categoryFilter.value) params.set('category', categoryFilter.value);
     if (brandFilter.value) params.set('brand', brandFilter.value);
     if (stockFilter.value !== 'all') params.set('stock', stockFilter.value);
     if (minPriceInput && minPriceInput.value) params.set('min_price', minPriceInput.value);
     if (maxPriceInput && maxPriceInput.value) params.set('max_price', maxPriceInput.value);
     const url = params.toString() ? `?${params.toString()}` : window.location.pathname;
     window.history.replaceState({}, '', url);
   }

   searchInput.addEventListener('input', () => { filterProducts(); applyUrlFilters(); });
   categoryFilter.addEventListener('change', () => { filterProducts(); applyUrlFilters(); });
   brandFilter.addEventListener('change', () => { filterProducts(); applyUrlFilters(); });
   stockFilter.addEventListener('change', () => { filterProducts(); applyUrlFilters(); });
   if (minPriceInput) minPriceInput.addEventListener('change', () => { filterProducts(); applyUrlFilters(); });
   if (maxPriceInput) maxPriceInput.addEventListener('change', () => { filterProducts(); applyUrlFilters(); });

    // Add to Cart AJAX handling
    document.querySelectorAll('.add-to-cart-form').forEach(form => {
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        const btn = form.querySelector('button[type="submit"]');
        const originalHTML = btn.innerHTML;
        
        btn.disabled = true;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm" role="status"></span>';
        
        try {
          const formData = new FormData(form);
          const response = await fetch(form.action, {
            method: 'POST',
            body: formData,
            headers: {
              'X-Requested-With': 'XMLHttpRequest',
              'X-CSRFToken': form.querySelector('[name=csrfmiddlewaretoken]').value
            }
          });
          
          if (response.ok) {
            const data = await response.json();
            if (data.success && data.cart_count !== undefined) {
              // Update total item quantity in the navbar, creating the badge
              // when the cart was empty before this request.
              const cartLink = document.querySelector('.cart-nav-link');
              if (cartLink) {
                let badge = cartLink.querySelector('.cart-count-badge');
                const count = Number(data.cart_count);
                if (count > 0) {
                  if (!badge) {
                    const newBadge = document.createElement('span');
                    newBadge.id = 'cartCountBadge';
                    newBadge.className = 'badge text-bg-primary position-absolute translate-middle ms-1 cart-count-badge';
                    newBadge.style.top = '0.45rem';
                    cartLink.appendChild(newBadge);
                    badge = newBadge;
                  }
                  badge.textContent = count;
                  badge.style.display = '';
                } else if (badge) {
                  badge.remove();
                }
              }
              
              // Visual feedback
              btn.innerHTML = '<i class="bi bi-check"></i>';
              btn.classList.remove('btn-outline-primary');
              btn.classList.add('btn-success');
              setTimeout(() => {
                btn.innerHTML = originalHTML;
                btn.classList.remove('btn-success');
                btn.classList.add('btn-outline-primary');
              }, 1500);
            }
          } else {
            const error = await response.json();
            alert(error.message || 'Failed to add to cart');
            btn.innerHTML = originalHTML;
          }
        } catch (err) {
          console.error('Add to cart error:', err);
          alert('Failed to add to cart');
          btn.innerHTML = originalHTML;
        } finally {
          btn.disabled = false;
        }
      });
    });
