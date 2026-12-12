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

// === 5. КАТАЛОГ, АВТОРИЗАЦИЯ, СЕРВЕРНАЯ КОРЗИНА И ОФОРМЛЕНИЕ ЗАКАЗА ===

document.addEventListener('DOMContentLoaded', function() {
    const catalogGrid = document.getElementById('catalog-grid');
    const modal = document.getElementById('art-modal');
    const openAuthBtn = document.getElementById('open-auth-btn');
    if (!modal && !catalogGrid && !openAuthBtn) return;

    // --- Конфигурация эндпоинтов микросервисов ---
    const API = {
        catalogItems: '/api/v1/catalog/items',
        catalogView: (id) => `/api/v1/catalog/items/${id}/view`,
        cart: '/api/v1/cart',
        cartItems: '/api/v1/cart/items',
        cartItem: (id) => `/api/v1/cart/items/${id}`,
        cartMerge: '/api/v1/cart/merge',
        authRegister: '/api/v1/auth/register',
        authLogin: '/api/v1/auth/login',
        authRefresh: '/api/v1/auth/refresh',
        authLogout: '/api/v1/auth/logout',
        authVerifyEmail: '/api/v1/auth/verify-email',
        authMe: '/api/v1/auth/me',
        orders: '/api/v1/orders',
    };

    const TOKEN_STORAGE_KEY = 'alyakina_auth_tokens';

    // --- Элементы модального окна картины ---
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

    // --- Элементы корзины ---
    const openCartBtn = document.getElementById('open-cart-btn');
    const cartCountEl = document.getElementById('cart-count');
    const cartModal = document.getElementById('cart-modal');
    const closeCartBtn = document.getElementById('close-cart-modal');
    const cartReserveBanner = document.getElementById('cart-reserve-banner');
    const cartReserveTimer = document.getElementById('cart-reserve-timer');
    const cartItemsList = document.getElementById('cart-items-list');
    const cartSummary = document.getElementById('cart-summary');
    const cartTotalPrice = document.getElementById('cart-total-price');
    const cartAuthHint = document.getElementById('cart-auth-hint');
    const cartLoginPromptBtn = document.getElementById('cart-login-prompt-btn');
    const orderForm = document.getElementById('order-form');
    const orderStatusMsg = document.getElementById('order-status-msg');

    // --- Элементы авторизации ---
    const authModal = document.getElementById('auth-modal');
    const closeAuthModalBtn = document.getElementById('close-auth-modal');
    const authGuestView = document.getElementById('auth-guest-view');
    const authProfileView = document.getElementById('auth-profile-view');
    const tabLoginBtn = document.getElementById('tab-login-btn');
    const tabRegisterBtn = document.getElementById('tab-register-btn');
    const loginForm = document.getElementById('login-form');
    const registerForm = document.getElementById('register-form');
    const logoutBtn = document.getElementById('logout-btn');
    const profileEmailDisplay = document.getElementById('profile-email-display');
    const profileVerifiedBadge = document.getElementById('profile-verified-badge');
    const authStatusMsg = document.getElementById('auth-status-msg');
    const toastEl = document.getElementById('toast-notification');

    // --- Состояние приложения ---
    let catalogItems = [];
    let currentModalItem = null;
    let cartState = {
        items: [],
        total_amount: 0,
        expires_in_seconds: null,
    };
    let currentUser = null;
    let reserveCountdownInterval = null;
    let remainingSeconds = 0;
    let toastTimeout = null;

    // --- Утилиты ---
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
        return Number(num || 0).toLocaleString('ru-RU') + ' руб.';
    }

    function showToast(message, durationMs = 3500) {
        if (!toastEl || !message) return;
        toastEl.textContent = message;
        toastEl.classList.remove('hidden');
        if (toastTimeout) clearTimeout(toastTimeout);
        toastTimeout = setTimeout(() => {
            toastEl.classList.add('hidden');
        }, durationMs);
    }

    function setStatusMessage(el, text, type = '') {
        if (!el) return;
        el.textContent = text;
        el.classList.remove('is-error', 'is-success');
        if (type === 'error') el.classList.add('is-error');
        if (type === 'success') el.classList.add('is-success');
    }

    // --- Работа с JWT токенами и единый fetch ---
    function getStoredTokens() {
        try {
            return JSON.parse(localStorage.getItem(TOKEN_STORAGE_KEY) || 'null');
        } catch {
            return null;
        }
    }

    function saveTokens(tokens) {
        if (!tokens || !tokens.access_token) {
            localStorage.removeItem(TOKEN_STORAGE_KEY);
            return;
        }
        localStorage.setItem(TOKEN_STORAGE_KEY, JSON.stringify({
            access_token: tokens.access_token,
            refresh_token: tokens.refresh_token || null,
        }));
    }

    function clearAuthSession() {
        localStorage.removeItem(TOKEN_STORAGE_KEY);
        currentUser = null;
        updateAuthUI();
    }

    async function refreshAccessToken() {
        const tokens = getStoredTokens();
        if (!tokens || !tokens.refresh_token) return false;

        try {
            const res = await fetch(API.authRefresh, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                credentials: 'include',
                body: JSON.stringify({ refresh_token: tokens.refresh_token }),
            });
            if (!res.ok) {
                clearAuthSession();
                return false;
            }
            const data = await res.json();
            saveTokens(data);
            return true;
        } catch {
            return false;
        }
    }

    async function apiFetch(url, options = {}, retryOn401 = true) {
        const headers = new Headers(options.headers || {});
        if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
            headers.set('Content-Type', 'application/json');
        }

        const tokens = getStoredTokens();
        if (tokens && tokens.access_token) {
            headers.set('Authorization', `Bearer ${tokens.access_token}`);
        }

        const response = await fetch(url, {
            ...options,
            headers,
            credentials: 'include',
        });

        if (response.status === 401 && retryOn401 && tokens && tokens.refresh_token) {
            const refreshed = await refreshAccessToken();
            if (refreshed) {
                return apiFetch(url, options, false);
            }
        }

        return response;
    }

    async function parseErrorDetail(response, fallbackMsg) {
        try {
            const data = await response.json();
            if (typeof data.detail === 'string') return data.detail;
            if (Array.isArray(data.detail) && data.detail[0]?.msg) return data.detail[0].msg;
            if (data.message) return data.message;
        } catch {
            // Игнорируем ошибку парсинга JSON
        }
        return fallbackMsg;
    }

    // --- Авторизация (auth-service) ---
    function updateAuthUI() {
        if (openAuthBtn) {
            if (currentUser) {
                const label = currentUser.full_name || currentUser.name || currentUser.email || 'П Р О Ф И Л Ь';
                openAuthBtn.textContent = label;
                openAuthBtn.classList.add('is-logged-in');
            } else {
                openAuthBtn.textContent = 'В О Й Т И';
                openAuthBtn.classList.remove('is-logged-in');
            }
        }

        if (authGuestView && authProfileView) {
            if (currentUser) {
                authGuestView.classList.add('hidden');
                authProfileView.classList.remove('hidden');
                if (profileEmailDisplay) {
                    profileEmailDisplay.textContent = currentUser.email || '';
                }
                if (profileVerifiedBadge) {
                    const isVerified = currentUser.is_verified ?? currentUser.email_verified;
                    profileVerifiedBadge.textContent = isVerified === false
                        ? '• Email ожидает подтверждения (проверьте почту)'
                        : '• Аккаунт активен';
                }
            } else {
                authGuestView.classList.remove('hidden');
                authProfileView.classList.add('hidden');
            }
        }

        if (cartAuthHint) {
            if (currentUser || cartState.items.length === 0) {
                cartAuthHint.classList.add('hidden');
            } else {
                cartAuthHint.classList.remove('hidden');
            }
        }

        // Автоподстановка контактов в форму заказа для авторизованного пользователя
        if (currentUser) {
            const contactEl = document.getElementById('customer-contact');
            const nameEl = document.getElementById('customer-name');
            if (contactEl && !contactEl.value && currentUser.email) {
                contactEl.value = currentUser.email;
            }
            if (nameEl && !nameEl.value && (currentUser.full_name || currentUser.name)) {
                nameEl.value = currentUser.full_name || currentUser.name;
            }
        }
    }

    async function loadCurrentUser() {
        const tokens = getStoredTokens();
        if (!tokens || !tokens.access_token) {
            currentUser = null;
            updateAuthUI();
            return;
        }
        try {
            const res = await apiFetch(API.authMe);
            if (res.ok) {
                currentUser = await res.json();
            } else {
                clearAuthSession();
            }
        } catch {

            // Сеть временно недоступна

        }
        updateAuthUI();
    }
    async function handleEmailVerificationFromUrl() {
        const params = new URLSearchParams(window.location.search);
        const verifyToken = params.get('token') || params.get('verify_token');
        if (!verifyToken) return;
        try {
            const res = await apiFetch(API.authVerifyEmail, {
                method: 'POST',
                body: JSON.stringify({ token: verifyToken }),
            }, false);
            if (res.ok) {
                showToast('Email успешно подтверждён! Теперь вы можете войти.', 5000);

                // Убираем токен из адресной строки
                const cleanUrl = window.location.pathname;
                window.history.replaceState({}, document.title, cleanUrl);
                await loadCurrentUser();
            } else {
                const errText = await parseErrorDetail(res, 'Не удалось подтвердить email');
                // Исправлено: добавлены обратные кавычки
                showToast(`Ошибка подтверждения: ${errText}`, 5000);
            }
        } catch {
            // Игнорируем сетевой сбой при проверке
        }
    }

    function handlePaymentReturnFromUrl() {
        const params = new URLSearchParams(window.location.search);
        const paymentStatus = params.get('payment');
        const orderId = params.get('order_id');
        if (!paymentStatus) return;

        if (paymentStatus === 'paid') {
            showToast(
                orderId
                    ? `Оплата по заказу №${orderId} успешно прошла! Спасибо за покупку.`
                    : 'Оплата успешно прошла! Спасибо за покупку.',
                6000
            );
        } else if (paymentStatus === 'cancelled') {
            showToast(
                orderId
                    ? `Оплата по заказу №${orderId} отменена. Работы снова доступны в каталоге.`
                    : 'Оплата отменена. Работы снова доступны в каталоге.',
                6000
            );
        }

        // Очищаем query-параметры из адресной строки браузера
        window.history.replaceState({}, document.title, window.location.pathname);
    }

    function openAuthModal(defaultTab = 'login') {
        if (!authModal) return;
        setStatusMessage(authStatusMsg, '');
        if (!currentUser) {
            switchAuthTab(defaultTab);
        }
        authModal.classList.add('is-active');
        document.body.style.overflow = 'hidden';
    }
    function closeAuthModal() {
        if (!authModal) return;
        authModal.classList.remove('is-active');
        document.body.style.overflow = '';
    }
    function switchAuthTab(tab) {
        if (!tabLoginBtn || !tabRegisterBtn || !loginForm || !registerForm) return;
        setStatusMessage(authStatusMsg, '');
        if (tab === 'register') {
            tabRegisterBtn.classList.add('active');
            tabLoginBtn.classList.remove('active');
            registerForm.classList.remove('hidden');
            loginForm.classList.add('hidden');
        } else {
            tabLoginBtn.classList.add('active');
            tabRegisterBtn.classList.remove('active');
            loginForm.classList.remove('hidden');
            registerForm.classList.add('hidden');
        }
    }
    if (openAuthBtn) openAuthBtn.addEventListener('click', () => openAuthModal('login'));
    if (closeAuthModalBtn) closeAuthModalBtn.addEventListener('click', closeAuthModal);
    if (authModal) {
        authModal.addEventListener('click', (e) => {
            if (e.target === authModal) closeAuthModal();
        });
    }
    if (tabLoginBtn) tabLoginBtn.addEventListener('click', () => switchAuthTab('login'));
    if (tabRegisterBtn) tabRegisterBtn.addEventListener('click', () => switchAuthTab('register'));
    if (cartLoginPromptBtn) {
        cartLoginPromptBtn.addEventListener('click', () => {
            if (cartModal) cartModal.classList.remove('is-active');
            openAuthModal('login');
        });
    }
    async function completeAuthFlow(tokens, isNewUser) {
        saveTokens(tokens);
        await loadCurrentUser();

        // Сразу объединяем гостевую корзину (из cookie cart_session_id) с корзиной аккаунта

        try {
            const mergeRes = await apiFetch(API.cartMerge, {
                method: 'POST',
                body: JSON.stringify({ is_new_user: isNewUser }),
            });
            if (mergeRes.ok) {
                const mergedData = await mergeRes.json();
                applyCartResponse(mergedData);
            } else {
                await fetchServerCart();
            }
        } catch {
            await fetchServerCart();
        }
        await fetchCatalogItems();
        closeAuthModal();
        showToast(isNewUser ? 'Добро пожаловать! Аккаунт создан.' : 'Вы успешно вошли в аккаунт.');
    }
    if (loginForm) {
        loginForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const submitBtn = document.getElementById('login-submit-btn');
            if (submitBtn) submitBtn.disabled = true;
            setStatusMessage(authStatusMsg, 'Выполняется вход...');
            const email = document.getElementById('login-email')?.value.trim() || '';
            const password = document.getElementById('login-password')?.value || '';
            try {
                const res = await apiFetch(API.authLogin, {
                    method: 'POST',
                    body: JSON.stringify({ email, password }),
                }, false);
                if (!res.ok) {
                    const msg = await parseErrorDetail(res, 'Неверный email или пароль');
                    throw new Error(msg);
                }
                const tokens = await res.json();
                loginForm.reset();
                await completeAuthFlow(tokens, false);
            } catch (err) {
                setStatusMessage(authStatusMsg, err.message, 'error');
            } finally {
                if (submitBtn) submitBtn.disabled = false;
            }
        });
    }
    if (registerForm) {
        registerForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            const submitBtn = document.getElementById('register-submit-btn');
            if (submitBtn) submitBtn.disabled = true;
            setStatusMessage(authStatusMsg, 'Создаём аккаунт...');
            const name = document.getElementById('register-name')?.value.trim() || '';
            const email = document.getElementById('register-email')?.value.trim() || '';
            const password = document.getElementById('register-password')?.value || '';
            const registerPayload = { email, password };
            if (name) registerPayload.full_name = name;
            try {
                const regRes = await apiFetch(API.authRegister, {
                    method: 'POST',
                    body: JSON.stringify(registerPayload),
                }, false);
                if (!regRes.ok) {
                    const msg = await parseErrorDetail(regRes, 'Ошибка регистрации');
                    throw new Error(msg);
                }

                // Сразу логиним нового пользователя и переносим его корзину

                const loginRes = await apiFetch(API.authLogin, {
                    method: 'POST',
                    body: JSON.stringify({ email, password }),
                }, false);
                if (!loginRes.ok) {
                    registerForm.reset();
                    switchAuthTab('login');
                    setStatusMessage(authStatusMsg, 'Аккаунт создан! Войдите, используя свой email и пароль.', 'success');
                    return;
                }
                const tokens = await loginRes.json();
                registerForm.reset();
                await completeAuthFlow(tokens, true);
            } catch (err) {
                setStatusMessage(authStatusMsg, err.message, 'error');
            } finally {
                if (submitBtn) submitBtn.disabled = false;
            }
        });
    }

    if (logoutBtn) {
        logoutBtn.addEventListener('click', async () => {
            const tokens = getStoredTokens();
            if (tokens && tokens.refresh_token) {
                await apiFetch(API.authLogout, {
                    method: 'POST',
                    body: JSON.stringify({ refresh_token: tokens.refresh_token }),
                }, false).catch(() => {});
            }
            clearAuthSession();
            await fetchServerCart();
            await fetchCatalogItems();
            closeAuthModal();
            showToast('Вы вышли из аккаунта');
        });
    }

    // --- Серверная корзина (cart-service) и таймер резерва ---

    function isInCart(artworkId) {
        return cartState.items.some(item => Number(item.artwork_id) === Number(artworkId));
    }
    function stopReserveCountdown() {
        if (reserveCountdownInterval) {
            clearInterval(reserveCountdownInterval);
            reserveCountdownInterval = null;
        }
    }
    function updateTimerDisplay() {
        if (!cartReserveTimer) return;
        const mins = Math.floor(remainingSeconds / 60);
        const secs = remainingSeconds % 60;
        // Исправлено: добавлены обратные кавычки вокруг шаблона времени
        cartReserveTimer.textContent = `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
    }

    function startReserveCountdown(seconds) {
        stopReserveCountdown();
        if (!seconds || seconds <= 0 || cartState.items.length === 0) {
            if (cartReserveBanner) cartReserveBanner.classList.add('hidden');
            return;
        }
        remainingSeconds = Math.floor(seconds);
        if (cartReserveBanner) cartReserveBanner.classList.remove('hidden');
        updateTimerDisplay();
        reserveCountdownInterval = setInterval(async () => {
            remainingSeconds -= 1;
            if (remainingSeconds <= 0) {
                stopReserveCountdown();
                if (cartReserveBanner) cartReserveBanner.classList.add('hidden');
                showToast('Время бронирования истекло, корзина обновлена.');
                await fetchServerCart();
                await fetchCatalogItems();
                return;
            }
            updateTimerDisplay();
        }, 1000);
    }
    function computeMinSecondsLeft(items, fallbackSeconds) {
        if (typeof fallbackSeconds === 'number' && fallbackSeconds > 0) {
            return fallbackSeconds;
        }
        let minSec = null;
        const nowMs = Date.now();
        for (const item of items) {
            if (typeof item.seconds_left === 'number' && item.seconds_left > 0) {
                minSec = minSec === null ? item.seconds_left : Math.min(minSec, item.seconds_left);
            } else if (item.reserved_until) {
                const diff = Math.floor((new Date(item.reserved_until).getTime() - nowMs) / 1000);
                if (diff > 0) {
                    minSec = minSec === null ? diff : Math.min(minSec, diff);
                }
            }
        }
        return minSec;
    }
    function applyCartResponse(data) {
        const items = Array.isArray(data?.items) ? data.items : [];
        const total = data?.total_amount ?? items.reduce((acc, i) => acc + Number(i.price || 0), 0);
        const expiresIn = computeMinSecondsLeft(items, data?.expires_in_seconds ?? data?.ttl_seconds);
        cartState = {
            items,
            total_amount: total,
            expires_in_seconds: expiresIn,
        };
        updateCartUI();
        renderCatalogCards();
        updateModalCartButton();
    }
    async function fetchServerCart() {
        try {
            const res = await apiFetch(API.cart);
            if (!res.ok) return;
            const data = await res.json();
            applyCartResponse(data);
        } catch (err) {
            console.error('Ошибка загрузки корзины:', err);
        }
    }

    async function addToServerCart(artworkId) {
        try {
            const res = await apiFetch(API.cartItems, {
                method: 'POST',
                body: JSON.stringify({ artwork_id: Number(artworkId) }),
            });
            if (!res.ok) {
                const msg = await parseErrorDetail(res, 'Не удалось добавить картину в корзину');
                showToast(msg, 4000);
                await fetchCatalogItems();
                return;
            }
            const result = await res.json();
            await fetchServerCart();
            await fetchCatalogItems();
            const toastMsg = result.message || 'Картина добавлена в корзину и забронирована на 20 минут';
            showToast(toastMsg, 4000);
        } catch {
            showToast('Сервис корзины временно недоступен');
        }
    }
    async function removeFromServerCart(artworkId) {
        try {
            const res = await apiFetch(API.cartItem(Number(artworkId)), {
                method: 'DELETE',
            });
            if (!res.ok && res.status !== 204 && res.status !== 404) {
                const msg = await parseErrorDetail(res, 'Не удалось удалить работу из корзины');
                showToast(msg);
                return;
            }
            await fetchServerCart();
            await fetchCatalogItems();
        } catch {
            showToast('Ошибка при удалении работы из корзины');
        }
    }

    async function toggleCartItem(item) {
        if (!item) return;
        const id = Number(item.id);
        if (isInCart(id)) {
            await removeFromServerCart(id);
        } else {
            if (!item.is_available || item.status === 'sold' || item.status === 'reserved') {
                showToast('Эта работа сейчас недоступна для добавления');
                return;
            }
            await addToServerCart(id);
        }
    }

    function updateModalCartButton() {
        if (!modalAddToCartBtn || !currentModalItem) return;
        const inCart = isInCart(currentModalItem.id);
        if (currentModalItem.status === 'sold' || !currentModalItem.is_available) {
            modalAddToCartBtn.textContent = 'Продано';
            modalAddToCartBtn.disabled = true;
        } else if (inCart) {
            modalAddToCartBtn.textContent = 'В корзине (убрать)';
            modalAddToCartBtn.disabled = false;
        } else if (currentModalItem.status === 'reserved') {
            modalAddToCartBtn.textContent = 'Отложено другим покупателем';
            modalAddToCartBtn.disabled = true;
        } else {
            modalAddToCartBtn.textContent = 'Добавить в корзину';
            modalAddToCartBtn.disabled = false;
        }
    }

        function updateCartUI() {
            const items = cartState.items || [];
            if (cartCountEl) cartCountEl.textContent = items.length;
            updateAuthUI();

            if (!cartItemsList) return;

            if (items.length === 0) {
                stopReserveCountdown();
                if (cartReserveBanner) cartReserveBanner.classList.add('hidden');
                cartItemsList.innerHTML = 'Корзина пока пуста';
                if (cartSummary) cartSummary.classList.add('hidden');
            }

            if (cartReserveBanner) cartReserveBanner.classList.remove('hidden');
            startReserveCountdown(cartState.expires_in_seconds);

            cartItemsList.innerHTML = items.map(item => {
                const artId = Number(item.artwork_id);
                const catalogRef = catalogItems.find(c => Number(c.id) === artId) || {};
                
                // Исправлено: добавлены обратные кавычки
                const title = item.title || catalogRef.title || `Работа #${artId}`;
                const author = item.author || catalogRef.author || 'Ирина Алякина';
                const size = item.size || catalogRef.size || '';
                const imageUrl = item.image_url || catalogRef.image_url || '';
                const price = item.price ?? catalogRef.price ?? 0;

                // Исправлено: HTML и вложенный шаблон обёрнуты в обратные кавычки
                return `
                    <div class="cart-item-row">
                        <img src="${escapeHtml(imageUrl)}" alt="${escapeHtml(title)}" class="cart-item-thumb">
                        <div class="cart-item-details">
                            <div class="cart-item-title">${escapeHtml(title)}</div>
                            <div class="cart-item-meta">${escapeHtml(author)}${size ? ` • ${escapeHtml(size)}` : ''}</div>
                        </div>
                        <div class="cart-item-price">${formatPrice(price)}</div>
                        <button type="button" class="cart-remove-btn" data-remove-id="${artId}" title="Удалить">&times;</button>
                    </div>
                `;
            }).join('');

            if (cartTotalPrice) cartTotalPrice.textContent = formatPrice(cartState.total_amount);
            if (cartSummary) cartSummary.classList.remove('hidden');
            if (orderForm) orderForm.classList.remove('hidden');

            cartItemsList.querySelectorAll('.cart-remove-btn').forEach(btn => {
                btn.addEventListener('click', async () => {
                    btn.disabled = true;
                    const id = Number(btn.getAttribute('data-remove-id'));
                    try {
                        await removeFromServerCart(id);
                    } finally {
                        // Разблокируем кнопку, если элемент не удалился из DOM из-за ошибки сети
                        if (document.body.contains(btn)) {
                            btn.disabled = false;
                        }
                    }
                });
            });
        }

        // --- Каталог работ (catalog-service) ---

        function getArtworkStatusInfo(item) {
            const inCart = isInCart(item.id);
            if (item.status === 'sold' || !item.is_available) {
                return { text: '• Продано', cssClass: 'is-sold' };
            }
            if (inCart) {
                return { text: '• Отложено вами', cssClass: 'is-reserved' };
            }
            if (item.status === 'reserved') {
                return { text: '• Отложено', cssClass: 'is-reserved' };
            }
            return { text: '• В наличии', cssClass: '' };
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
                const st = getArtworkStatusInfo(item);
                modalStatus.textContent = st.text;
                // Исправлено: шаблонная строка обёрнута в обратные кавычки перед вызовом .trim()
                modalStatus.className = `m-status ${st.cssClass}`.trim();
            }
            if (modalPrice) modalPrice.textContent = formatPrice(item.price);
            updateModalCartButton();
            modal.classList.add('is-active');
            document.body.style.overflow = 'hidden';
            modal.focus();

            // Отправляем событие просмотра в catalog-service -> Kafka
            apiFetch(API.catalogView(item.id), { method: 'POST' }).catch(() => {});
        }


        function renderCatalogCards() {
            if (!catalogGrid) return;
            if (!catalogItems.length) {
                catalogGrid.innerHTML = 'В каталоге пока нет работ';
                return;
            }

            catalogGrid.innerHTML = catalogItems.map(item => {
                const inCart = isInCart(item.id);
                const st = getArtworkStatusInfo(item);
                let btnHtml = '';

                if (item.status === 'sold' || !item.is_available) {
                    btnHtml = '<button type="button" class="card-cart-btn" disabled>Продано</button>';
                } else if (inCart) {
                    btnHtml = `<button type="button" class="card-cart-btn in-cart" data-cart-id="${item.id}">В корзине ✓</button>`;
                } else if (item.status === 'reserved') {
                    btnHtml = '<button type="button" class="card-cart-btn" disabled>Отложено</button>';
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
                            <div class="status ${st.cssClass}">${escapeHtml(st.text)}</div>
                            <div class="price">${formatPrice(item.price)}</div>
                            ${btnHtml}
                        </div>
                    </div>
                `;
            }).join('');

            // Исправлено: обработчики перенесены ВНУТРЬ renderCatalogCards(), чтобы они срабатывали после каждой перерисовки
            catalogGrid.querySelectorAll('.open-modal-btn').forEach(link => {
                link.addEventListener('click', (e) => {
                    e.preventDefault();
                    const id = Number(link.getAttribute('data-item-id'));
                    const item = catalogItems.find(i => Number(i.id) === id);
                    if (item) openArtModal(item);
                });
            });

            catalogGrid.querySelectorAll('.card-cart-btn[data-cart-id]').forEach(btn => {
                btn.addEventListener('click', async (e) => {
                    e.preventDefault();
                    btn.disabled = true;
                    const id = Number(btn.getAttribute('data-cart-id'));
                    const item = catalogItems.find(i => Number(i.id) === id);
                    try {
                        if (item) await toggleCartItem(item);
                    } finally {
                        if (document.body.contains(btn)) {
                            btn.disabled = false;
                        }
                    }
                });
            });
        } // Исправлено: закрываем функцию только здесь, лишняя скобка ниже удалена


        async function fetchCatalogItems() {
            if (!catalogGrid) return;
            try {
                const res = await apiFetch(API.catalogItems, { cache: 'no-store' });
                if (!res.ok) throw new Error(`HTTP ${res.status}`);
                const data = await res.json();
                if (data.status === 'success' && Array.isArray(data.items)) {
                    catalogItems = data.items;
                    renderCatalogCards();
                    if (currentModalItem) {
                        const updated = catalogItems.find(i => Number(i.id) === Number(currentModalItem.id));
                        if (updated) {
                            currentModalItem = updated;
                            updateModalCartButton();
                        }
                    }
                }
            } catch (err) {
                console.error('Ошибка загрузки каталога:', err);
                catalogGrid.innerHTML = 'Не удалось загрузить каталог работ.';
            }
        }
        if (modalAddToCartBtn) {
            modalAddToCartBtn.addEventListener('click', async () => {
                if (!currentModalItem) return;
                modalAddToCartBtn.disabled = true;
                try {
                    await toggleCartItem(currentModalItem);
                } finally {
                    // Исправлено: обновляем состояние кнопки после завершения запроса (даже при ошибке)
                    updateModalCartButton();
                }
            });
        }

        // --- Управление окном корзины и отправка заказа (order-service) ---

        if (openCartBtn && cartModal) {
            openCartBtn.addEventListener('click', async () => {
                setStatusMessage(orderStatusMsg, '');
                cartModal.classList.add('is-active');
                document.body.style.overflow = 'hidden';
                await fetchServerCart();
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
        if (orderForm && !orderForm.dataset.bound) {
            orderForm.dataset.bound = 'true';
            orderForm.addEventListener('submit', async (e) => {
                e.preventDefault();
                if (!cartState.items.length) return;

                // Проверяем, что пользователь авторизован
                const hasAuth = (typeof currentUser !== 'undefined' && currentUser !== null)
                    || Boolean(localStorage.getItem('access_token'));
                if (!hasAuth) {
                    setStatusMessage(
                        orderStatusMsg,
                        'Для оформления заказа необходимо войти в аккаунт или зарегистрироваться.',
                        'error'
                    );
                    if (typeof showToast === 'function') {
                        showToast('Войдите или зарегистрируйтесь, чтобы оформить заказ');
                    }
                    if (typeof openAuthModal === 'function') {
                        setTimeout(() => openAuthModal('login'), 1500);
                    }
                    return;
                }

                const submitBtn = document.getElementById('submit-order-btn');
                if (submitBtn) submitBtn.disabled = true;
                setStatusMessage(orderStatusMsg, 'Оформляем заказ и формируем ссылку на оплату...');

                const nameEl = document.getElementById('customer-name');
                const contactEl = document.getElementById('customer-contact');
                const addressEl = document.getElementById('delivery-address');
                const commentEl = document.getElementById('customer-comment');

                const orderItemsPayload = cartState.items.map(item => {
                    const artId = Number(item.artwork_id);
                    const catalogRef = catalogItems.find(c => Number(c.id) === artId) || {};
                    return {
                        artwork_id: String(artId),
                        title: item.title || catalogRef.title || `Работа #${artId}`,
                        price: item.price ?? catalogRef.price ?? 0,
                    };
                });

                const payload = {
                    customer_name: nameEl ? nameEl.value.trim() : '',
                    customer_contact: contactEl ? contactEl.value.trim() : '',
                    delivery_address: addressEl && addressEl.value.trim() ? addressEl.value.trim() : null,
                    comment: commentEl && commentEl.value.trim() ? commentEl.value.trim() : null,
                    items: orderItemsPayload,
                };

                try {
                    const resp = await apiFetch(API.orders, {
                        method: 'POST',
                        body: JSON.stringify(payload),
                    });
                    if (!resp.ok) {
                        const msg = await parseErrorDetail(resp, 'Ошибка при оформлении заказа');
                        throw new Error(msg);
                    }
                    const result = await resp.json();

                    cartState = { items: [], total_amount: 0, expires_in_seconds: null };
                    updateCartUI();
                    orderForm.reset();
                    updateAuthUI();
                    await fetchCatalogItems();
                    updateModalCartButton();

                    if (result.payment_url) {
                        setStatusMessage(
                            orderStatusMsg,
                            `Заказ №${result.order_id} создан! Переходим на страницу оплаты...`,
                            'success'
                        );
                        window.location.href = result.payment_url;
                        return;
                    }

                    setStatusMessage(
                        orderStatusMsg,
                        `Спасибо! Заказ №${result.order_id} принят (сумма: ${formatPrice(result.total_amount)}). Художник скоро свяжется с вами.`,
                        'success'
                    );
                } catch (err) {
                    setStatusMessage(orderStatusMsg, `Ошибка: ${err.message}`, 'error');
                } finally {
                    if (submitBtn) submitBtn.disabled = false;
                }
            });
        }

        // --- Зум изображения в модальном окне ---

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
                if (authModal && authModal.classList.contains('is-active')) {
                    closeAuthModal();
                }
            }
        });
        
        // --- Первичная инициализация страницы ---

        (async function initPage() {
            handlePaymentReturnFromUrl();
            await handleEmailVerificationFromUrl();
            await loadCurrentUser();
            await Promise.all([
                fetchCatalogItems(),
                fetchServerCart(),
            ]);

        })();
 });
