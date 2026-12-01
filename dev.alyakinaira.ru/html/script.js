document.addEventListener('DOMContentLoaded', function() {

    // === 1. МОБИЛЬНОЕ МЕНЮ ===
    const menuToggle = document.querySelector('.menu-toggle');
    const navigationButtons = document.querySelector('.navigation-buttons');

    if (menuToggle && navigationButtons) {
        menuToggle.addEventListener('click', function() {
            navigationButtons.classList.toggle('active');
            menuToggle.textContent = navigationButtons.classList.contains('active') ? '✕' : '☰';
        });
    }

    // === 2. ЕДИНАЯ ЛОГИКА МОДАЛЬНОГО ОКНА (ПОДДЕРЖКА ФОТО И ВИДЕО) ===
    const authorModal = document.getElementById('author-modal');
    let authorModalImg = document.getElementById('author-modal-img');
    const closeAuthorBtn = document.getElementById('close-author-modal');

    let activeModalMedia = [];
    let currentModalIndex = 0;

    let isDragging = false;
    let startX = 0, startY = 0;
    let currentX = 0, currentY = 0;
    let scale = 1;
    const baseScale = 1;
    const maxScale = 4;
    const minScale = 0.8;
    let lastTapTime = 0;
    let initialPinchDistance = 0;
    let initialScaleOnPinch = 1;

    let modalPrevBtn = null;
    let modalNextBtn = null;
    let modalVideoEl = null;

    if (authorModal) {
        modalPrevBtn = authorModal.querySelector('.modal-arrow.prev');
        modalNextBtn = authorModal.querySelector('.modal-arrow.next');

        if (!modalPrevBtn) {
            modalPrevBtn = document.createElement('button');
            modalPrevBtn.className = 'modal-arrow prev';
            modalPrevBtn.innerHTML = '&#10094;';
            authorModal.appendChild(modalPrevBtn);

            modalNextBtn = document.createElement('button');
            modalNextBtn.className = 'modal-arrow next';
            modalNextBtn.innerHTML = '&#10095;';
            authorModal.appendChild(modalNextBtn);
        }

        modalVideoEl = authorModal.querySelector('.modal-video-player');
        if (!modalVideoEl) {
            modalVideoEl = document.createElement('video');
            modalVideoEl.className = 'modal-video-player';
            modalVideoEl.controls = true;
            modalVideoEl.playsInline = true;
            modalVideoEl.style.display = 'none';
            modalVideoEl.style.maxWidth = '90vw';
            modalVideoEl.style.maxHeight = '80vh';

            const contentWrapper = authorModal.querySelector('.modal-content-wrapper') || authorModal;
            contentWrapper.appendChild(modalVideoEl);
        }

        function updateTransform() {
            if (authorModalImg && authorModalImg.style.display !== 'none') {
                authorModalImg.style.transform = `translate(${currentX}px, ${currentY}px) scale(${scale})`;
            }
        }

        function resetPosition() {
            currentX = 0;
            currentY = 0;
            scale = 1;
            if (authorModalImg) {
                authorModalImg.classList.remove('is-dragging');
                updateTransform();
            }
        }

        function renderModalMedia() {
            if (!activeModalMedia.length) return;
            const currentItem = activeModalMedia[currentModalIndex];

            resetPosition();

            if (currentItem.type === 'video') {
                if (authorModalImg) authorModalImg.style.display = 'none';
                if (modalVideoEl) {
                    modalVideoEl.style.display = 'block';
                    modalVideoEl.src = currentItem.src;
                    modalVideoEl.play().catch(() => {});
                }
            } else {
                if (modalVideoEl) {
                    modalVideoEl.pause();
                    modalVideoEl.style.display = 'none';
                }
                if (authorModalImg) {
                    authorModalImg.style.display = 'block';
                    authorModalImg.src = currentItem.src;
                }
            }
        }

        window.openModalWithImages = function(mediaArray, startIndex = 0) {
            activeModalMedia = mediaArray;
            currentModalIndex = startIndex;

            authorModal.classList.add('show');
            authorModal.style.display = 'flex';
            document.body.classList.add('modal-open');

            renderModalMedia();

            if (activeModalMedia.length > 1) {
                if (modalPrevBtn) modalPrevBtn.style.display = 'block';
                if (modalNextBtn) modalNextBtn.style.display = 'block';
            } else {
                if (modalPrevBtn) modalPrevBtn.style.display = 'none';
                if (modalNextBtn) modalNextBtn.style.display = 'none';
            }
        };

        function closeModal() {
            authorModal.classList.remove('show');
            authorModal.style.display = 'none';
            document.body.classList.remove('modal-open');

            if (modalVideoEl) {
                modalVideoEl.pause();
                modalVideoEl.src = '';
                modalVideoEl.style.display = 'none';
            }
            resetPosition();
        }

        if (closeAuthorBtn) closeAuthorBtn.addEventListener('click', closeModal);

        authorModal.addEventListener('click', function(e) {
            if (e.target === authorModal || e.target.classList.contains('modal-content-wrapper')) {
                closeModal();
            }
        });

        function modalNext() {
            if (activeModalMedia.length <= 1) return;
            currentModalIndex = (currentModalIndex + 1) % activeModalMedia.length;
            renderModalMedia();
        }

        function modalPrev() {
            if (activeModalMedia.length <= 1) return;
            currentModalIndex = (currentModalIndex - 1 + activeModalMedia.length) % activeModalMedia.length;
            renderModalMedia();
        }

        if (modalNextBtn) modalNextBtn.addEventListener('click', (e) => { e.stopPropagation(); modalNext(); });
        if (modalPrevBtn) modalPrevBtn.addEventListener('click', (e) => { e.stopPropagation(); modalPrev(); });

        document.addEventListener('keydown', (e) => {
            if (authorModal && authorModal.classList.contains('show')) {
                if (e.key === 'ArrowRight') modalNext();
                if (e.key === 'ArrowLeft') modalPrev();
                if (e.key === 'Escape') closeModal();
            }
        });
    }

    // === 3. ДИНАМИЧЕСКАЯ ЗАГРУЗКА МЕДИА ИЗ FLASK API ===
    const galleryItems = document.querySelectorAll('.gallery-item');
    const projectCache = {}; // Кэш для предотвращения повторных запросов

    async function fetchProjectMedia(projectId) {
        if (projectCache[projectId]) {
            return projectCache[projectId];
        }
        try {
            const response = await fetch(`/api/project/${projectId}`);
            if (!response.ok) throw new Error(`HTTP error! Status: ${response.status}`);
            const data = await response.json();
            if (data.status === 'success') {
                projectCache[projectId] = data.media;
                return data.media;
            }
        } catch (error) {
            console.error(`Ошибка загрузки медиа для проекта ${projectId}:`, error);
        }
        return [];
    }

    galleryItems.forEach(item => {
        const projectId = item.getAttribute('data-project-id');
        const imgEl = item.querySelector('.project-card-img');
        const videoEl = item.querySelector('.project-card-video');
        const prevBtn = item.querySelector('.card-arrow.prev');
        const nextBtn = item.querySelector('.card-arrow.next');

        let currentIndex = 0;

        async function renderCardMedia(index) {
            if (!projectId) return;
            const mediaList = await fetchProjectMedia(projectId);
            if (!mediaList.length) return;

            if (index < 0) index = mediaList.length - 1;
            if (index >= mediaList.length) index = 0;
            currentIndex = index;

            const currentItem = mediaList[currentIndex];

            if (currentItem.type === 'video' && videoEl) {
                if (imgEl) imgEl.style.display = 'none';
                videoEl.style.display = 'block';
                videoEl.src = currentItem.src;
                videoEl.play().catch(() => {});
            } else if (imgEl) {
                if (videoEl) {
                    videoEl.pause();
                    videoEl.style.display = 'none';
                }
                imgEl.style.display = 'block';
                imgEl.src = currentItem.src;
            }
        }

        if (prevBtn) {
            prevBtn.addEventListener('click', (e) => {
                e.preventDefault();
                e.stopPropagation();
                renderCardMedia(currentIndex - 1);
            });
        }

        if (nextBtn) {
            nextBtn.addEventListener('click', (e) => {
                e.preventDefault();
                e.stopPropagation();
                renderCardMedia(currentIndex + 1);
            });
        }

        // Клик по карточке — запрос к Flask и открытие модального окна
        item.addEventListener('click', async (e) => {
            if (e.target.closest('.card-arrow')) return;
            e.preventDefault();

            if (projectId) {
                const mediaList = await fetchProjectMedia(projectId);
                if (mediaList.length && window.openModalWithImages) {
                    window.openModalWithImages(mediaList, currentIndex);
                }
            }
        });
    });

    // Аватарка автора
    const authorLink = document.querySelector('.image-block .author-img-link');
    if (authorLink) {
        authorLink.addEventListener('click', function(e) {
            e.preventDefault();
            const imgSrc = this.getAttribute('href') || this.querySelector('img').src;
            if (window.openModalWithImages) {
                window.openModalWithImages([{ type: 'image', src: imgSrc }], 0);
            }
        });
    }
    // === 4. ОПРЕДЕЛЕНИЕ ГЕОЛОКАЦИИ (С ПОДДЕРЖКОЙ АСИНХРОННОГО ПОИСКА) ===
    const cityPopup = document.getElementById('city-popup');
    const cityPopupText = document.getElementById('city-popup-text');
    const closeCityBtn = document.getElementById('close-city-popup');

    if (cityPopup && cityPopupText) {
        if (closeCityBtn) {
            closeCityBtn.addEventListener('click', () => cityPopup.classList.add('hidden'));
        }

        const fetchLocation = (attempt = 1) => {
            const maxAttempts = 4; // Максимум 4 попытки (~6 секунд ожидания в фоне)

            fetch('/api/location')
                .then(res => res.json())
                .then(data => {
                    if (data.status === 'success' && data.city) {
                        cityPopupText.textContent = `Ваш город ${data.city}`;
                        cityPopup.classList.remove('hidden');
                        setTimeout(() => cityPopup.classList.add('hidden'), 10000);
                    } else if (data.status === 'processing' && attempt < maxAttempts) {
                    // Бэкенд отправил задачу в Kafka, повторяем запрос через 1.5 сек
                        setTimeout(() => fetchLocation(attempt + 1), 1500);
                    }
                })
                .catch(err => console.error('Ошибка определения геолокации:', err));
        };

        fetchLocation();
    }

});

// === 5. КАТАЛОГ, МОДАЛЬНОЕ ОКНО И КОРЗИНА ===

document.addEventListener('DOMContentLoaded', function() {
    const catalogGrid = document.getElementById('catalog-grid');
    const modal = document.getElementById('art-modal');
    if (!modal && !catalogGrid) return;

    // Элементы модального окна картины
    const closeBtn = modal ? modal.querySelector('.custom-modal-close') : null;
    const modalImg = document.getElementById('modal-target-img');
    const modalTitle = document.getElementById('modal-target-title');
    const modalAuthor = document.getElementById('modal-target-author');
    const modalMaterial = document.getElementById('modal-target-material');
    const modalSize = document.getElementById('modal-target-size');
    const modalStatus = document.getElementById('modal-target-status');
    const modalPrice = document.getElementById('modal-target-price');
    const modalAddToCartBtn = document.getElementById('modal-add-to-cart-btn');
    const mediaContainer = modal ? modal.querySelector('.custom-modal-media') : null;

    // Элементы корзины
    const openCartBtn = document.getElementById('open-cart-btn');
    const cartCountEl = document.getElementById('cart-count');
    const cartModal = document.getElementById('cart-modal');
    const closeCartBtn = document.getElementById('close-cart-modal');
    const cartItemsList = document.getElementById('cart-items-list');
    const cartSummary = document.getElementById('cart-summary');
    const cartTotalPrice = document.getElementById('cart-total-price');
    const orderForm = document.getElementById('order-form');
    const orderStatusMsg = document.getElementById('order-status-msg');

    let catalogItems = [];
    let currentModalItem = null;
    let cart = JSON.parse(localStorage.getItem('alyakina_cart') || '[]');

    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    function formatPrice(num) {
        return Number(num).toLocaleString('ru-RU') + ' руб.';
    }

    function saveCart() {
        localStorage.setItem('alyakina_cart', JSON.stringify(cart));
        updateCartUI();
    }

    function isInCart(itemId) {
        return cart.some(item => item.id === itemId);
    }

    function toggleCartItem(item) {
        if (!item || !item.is_available) return;
        if (isInCart(item.id)) {
            cart = cart.filter(c => c.id !== item.id);
        } else {
            cart.push({
                id: item.id,
                title: item.title,
                author: item.author,
                size: item.size,
                price: item.price,
                image_url: item.image_url
            });
        }
        saveCart();
        renderCatalogCards();
        updateModalCartButton();
    }

    function updateModalCartButton() {
        if (!modalAddToCartBtn || !currentModalItem) return;
        if (!currentModalItem.is_available) {
            modalAddToCartBtn.textContent = 'Продано';
            modalAddToCartBtn.disabled = true;
        } else if (isInCart(currentModalItem.id)) {
            modalAddToCartBtn.textContent = 'В корзине (убрать)';
            modalAddToCartBtn.disabled = false;
        } else {
            modalAddToCartBtn.textContent = 'Добавить в корзину';
            modalAddToCartBtn.disabled = false;
        }
    }

    function updateCartUI() {
        if (cartCountEl) cartCountEl.textContent = cart.length;
        if (!cartItemsList) return;

        if (cart.length === 0) {
            cartItemsList.innerHTML = '<p class="cart-empty-msg">Корзина пока пуста</p>';
            if (cartSummary) cartSummary.classList.add('hidden');
            if (orderForm) orderForm.classList.add('hidden');
            return;
        }

        let total = 0;
        cartItemsList.innerHTML = cart.map(item => {
            total += Number(item.price);
            return `
                <div class="cart-item-row">
                    <img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.title)}" class="cart-item-thumb">
                    <div class="cart-item-details">
                        <div class="cart-item-title">${escapeHtml(item.title)}</div>
                        <div class="cart-item-meta">${escapeHtml(item.author)} • ${escapeHtml(item.size)}</div>
                    </div>
                    <div class="cart-item-price">${formatPrice(item.price)}</div>
                    <button type="button" class="cart-remove-btn" data-remove-id="${item.id}" title="Удалить">&times;</button>
                </div>
            `;
        }).join('');

        if (cartTotalPrice) cartTotalPrice.textContent = formatPrice(total);
        if (cartSummary) cartSummary.classList.remove('hidden');
        if (orderForm) orderForm.classList.remove('hidden');

        cartItemsList.querySelectorAll('.cart-remove-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const id = Number(btn.getAttribute('data-remove-id'));
                cart = cart.filter(c => c.id !== id);
                saveCart();
                renderCatalogCards();
                updateModalCartButton();
            });
        });
    }

    function openArtModal(item) {
        if (!modal) return;
        currentModalItem = item;

        if (modalImg) {
            modalImg.src = item.image_url || '';
            modalImg.alt = item.title || '';
        }
        if (modalTitle) modalTitle.textContent = item.title || '';
        if (modalAuthor) modalAuthor.textContent = item.author || '';
        if (modalMaterial) modalMaterial.textContent = item.material || '';
        if (modalSize) modalSize.textContent = item.size || '';
        if (modalStatus) {
            modalStatus.textContent = item.is_available ? '• В наличии' : '• Продано / Забронировано';
        }
        if (modalPrice) modalPrice.textContent = formatPrice(item.price);

        updateModalCartButton();
        modal.classList.add('is-active');
        document.body.style.overflow = 'hidden';
        modal.focus();

        // Отправляем событие просмотра картины в catalog-service -> Kafka
        fetch(`/api/catalog/items/${item.id}/view`, { method: 'POST' }).catch(() => {});
    }

    function renderCatalogCards() {
        if (!catalogGrid) return;
        if (!catalogItems.length) {
            catalogGrid.innerHTML = '<p style="text-align: center; width: 100%; color: #8c8c8c;">В каталоге пока нет работ</p>';
            return;
        }

        catalogGrid.innerHTML = catalogItems.map(item => {
            const inCart = isInCart(item.id);
            const statusText = item.is_available ? '• В наличии' : '• Продано';
            let btnHtml = '';

            if (!item.is_available) {
                btnHtml = `<button type="button" class="card-cart-btn" disabled>Продано</button>`;
            } else if (inCart) {
                btnHtml = `<button type="button" class="card-cart-btn in-cart" data-cart-id="${item.id}">В корзине ✓</button>`;
            } else {
                btnHtml = `<button type="button" class="card-cart-btn" data-cart-id="${item.id}">В корзину</button>`;
            }

            return `
                <div class="gallery">
                    <a href="#" class="open-modal-btn" data-item-id="${item.id}">
                        <img src="${escapeHtml(item.image_url)}" alt="${escapeHtml(item.title)}">
                    </a>
                    <div class="desc">
                        <div class="title">${escapeHtml(item.title)}</div>
                        <div class="author">${escapeHtml(item.author)}</div>
                        <div class="material">${escapeHtml(item.material)}</div>
                        <div class="size">${item.size ? `(${escapeHtml(item.size)})` : ''}</div>
                        <div class="status">${statusText}</div>
                        <div class="price">${formatPrice(item.price)}</div>
                        ${btnHtml}
                    </div>
                </div>
            `;
        }).join('');

        catalogGrid.querySelectorAll('.open-modal-btn').forEach(link => {
            link.addEventListener('click', (e) => {
                e.preventDefault();
                const id = Number(link.getAttribute('data-item-id'));
                const item = catalogItems.find(i => i.id === id);
                if (item) openArtModal(item);
            });
        });

        catalogGrid.querySelectorAll('.card-cart-btn[data-cart-id]').forEach(btn => {
            btn.addEventListener('click', (e) => {
                e.preventDefault();
                const id = Number(btn.getAttribute('data-cart-id'));
                const item = catalogItems.find(i => i.id === id);
                if (item) toggleCartItem(item);
            });
        });
    }

    // Загружаем каталог из FastAPI (catalog-service)
    if (catalogGrid) {
        fetch('/api/catalog/items', { cache: 'no-store' })
            .then(res => {
                if (!res.ok) throw new Error(`HTTP ${res.status}`);
                return res.json();
            })
            .then(data => {
                if (data.status === 'success' && Array.isArray(data.items)) {
                    catalogItems = data.items;
                    // Убираем из корзины работы, которые уже успели продать
                    cart = cart.filter(c => catalogItems.some(i => i.id === c.id && i.is_available));
                    saveCart();
                    renderCatalogCards();
                }
            })
            .catch(err => {
                console.error('Ошибка загрузки каталога:', err);
                catalogGrid.innerHTML = '<p style="text-align: center; width: 100%; color: #b00;">Не удалось загрузить каталог работ.</p>';
            });
        }
    if (modalAddToCartBtn) {
        modalAddToCartBtn.addEventListener('click', () => {
            if (currentModalItem) toggleCartItem(currentModalItem);
        });
    }

    // Управление окном корзины

    if (openCartBtn && cartModal) {
        openCartBtn.addEventListener('click', () => {
            if (orderStatusMsg) orderStatusMsg.textContent = '';
            updateCartUI();
            cartModal.classList.add('is-active');
            document.body.style.overflow = 'hidden';
        });
    }

    if (closeCartBtn && cartModal) {
        closeCartBtn.addEventListener('click', () => {
            cartModal.classList.remove('is-active');
            document.body.style.overflow = '';
        });
    }
    
    if (cartModal) {
        cartModal.addEventListener('click', (e) => {
            if (e.target === cartModal) {
                cartModal.classList.remove('is-active');
                document.body.style.overflow = '';
            }
        });
    }

    // Отправка заказа в order-service

    if (orderForm) {
        orderForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            if (!cart.length) return;
            const submitBtn = document.getElementById('submit-order-btn');
            if (submitBtn) submitBtn.disabled = true;
            if (orderStatusMsg) orderStatusMsg.textContent = 'Оформляем заказ...';
            const nameEl = document.getElementById('customer-name');
            const contactEl = document.getElementById('customer-contact');
            const commentEl = document.getElementById('customer-comment');
            const payload = {
                customer_name: nameEl ? nameEl.value.trim() : '',
                customer_contact: contactEl ? contactEl.value.trim() : '',
                comment: commentEl ? commentEl.value.trim() : '',
                artwork_ids: cart.map(item => item.id)
            };
            
            try {
                const resp = await fetch('/api/orders', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                const result = await resp.json();
                if (!resp.ok) throw new Error(result.detail || 'Ошибка при оформлении заказа');
                
                // Помечаем купленные картины как проданные прямо на экране и очищаем корзину

                const boughtIds = new Set(payload.artwork_ids);
                catalogItems.forEach(item => {
                    if (boughtIds.has(item.id)) item.is_available = false;
                });
                cart = [];
                saveCart();
                renderCatalogCards();
                updateModalCartButton();
                orderForm.reset();
                if (orderStatusMsg) {
                    orderStatusMsg.textContent = `Спасибо! Заказ №${result.order_id} принят. Художник скоро свяжется с вами.`;
                }
            } catch (err) {
                if (orderStatusMsg) {
                    orderStatusMsg.textContent = `Ошибка: ${err.message}`;
                }
            } finally {
                if (submitBtn) submitBtn.disabled = false;
            }
        });
    }

    // --- ЕДИНЫЙ БЛОК ЗУМА ДЛЯ ПК И МОБИЛЬНЫХ ---

    function closeModal() {
        if (!modal) return;
        modal.classList.remove('is-active');
        document.body.style.overflow = '';
        resetZoom();
    }

    function resetZoom() {
        if (mediaContainer && modalImg) {
            mediaContainer.classList.remove('is-zoomed');
            modalImg.style.transformOrigin = 'center center';
        }
    }

    if (mediaContainer && modalImg) {
        let isPointerDown = false;
        let startX = 0;
        let startY = 0;
        function handleMove(clientX, clientY) {
            const rect = mediaContainer.getBoundingClientRect();
            const x = clientX - rect.left;
            const y = clientY - rect.top;
            const xPercent = Math.max(0, Math.min(100, (x / rect.width) * 100));
            const yPercent = Math.max(0, Math.min(100, (y / rect.height) * 100));
            modalImg.style.transformOrigin = `${xPercent}% ${yPercent}%`;
        }

        mediaContainer.addEventListener('pointerdown', function(e) {
            isPointerDown = true;
            startX = e.clientX;
            startY = e.clientY;
            if (e.pointerType === 'touch' && this.classList.contains('is-zoomed')) {
                mediaContainer.setPointerCapture(e.pointerId);
            }
        });

        mediaContainer.addEventListener('pointermove', function(e) {
            if (!this.classList.contains('is-zoomed')) return;
            if (e.pointerType === 'touch' && e.cancelable) e.preventDefault();
            handleMove(e.clientX, e.clientY);
        });

        mediaContainer.addEventListener('pointerup', function(e) {
            if (!isPointerDown) return;
            isPointerDown = false;
            const diffX = Math.abs(e.clientX - startX);
            const diffY = Math.abs(e.clientY - startY);
            if (diffX < 10 && diffY < 10) {
                this.classList.toggle('is-zoomed');
                if (!this.classList.contains('is-zoomed')) {
                    modalImg.style.transformOrigin = 'center center';
                } else {
                    handleMove(e.clientX, e.clientY);
                }
            }
            if (e.pointerType === 'touch' && mediaContainer.hasPointerCapture(e.pointerId)) {
                mediaContainer.releasePointerCapture(e.pointerId);
            }
        });

        mediaContainer.addEventListener('pointercancel', function(e) {
            isPointerDown = false;
            if (e.pointerType === 'touch' && mediaContainer.hasPointerCapture(e.pointerId)) {
                mediaContainer.releasePointerCapture(e.pointerId);
            }
        });

        mediaContainer.addEventListener('pointerleave', function(e) {
            isPointerDown = false;
            if (e.pointerType === 'mouse') resetZoom();
        });
    }

    if (closeBtn) closeBtn.addEventListener('click', closeModal);
    if (modal) {
        modal.addEventListener('click', function(e) {
            if (e.target === modal) closeModal();
        });
    }

    document.addEventListener('keydown', function(e) {
        if (e.key === 'Escape') {
            if (modal && modal.classList.contains('is-active')) closeModal();
            if (cartModal && cartModal.classList.contains('is-active')) {
                cartModal.classList.remove('is-active');
                document.body.style.overflow = '';
            }
        }
    });

    updateCartUI();

});
