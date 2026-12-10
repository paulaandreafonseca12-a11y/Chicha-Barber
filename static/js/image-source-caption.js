(function () {
  const defaultSourceName = 'Chicha Barber - Fuente propia';
  const excludedSource = /(?:logo|avatar|perfil|comprobante)/i;
  const minimumWidth = 100;
  const minimumHeight = 70;

  function addImageCaption(image) {
    if (image.closest('#carouselBarber')) {
      image.dataset.sourceCaption = 'added';
      return;
    }

    if (
      image.dataset.sourceCaption === 'added' ||
      excludedSource.test(image.currentSrc || image.src)
    ) {
      return;
    }

    const addCaption = function () {
      if (image.dataset.sourceCaption === 'added') {
        return;
      }

      const bounds = image.getBoundingClientRect();
      const hiddenCarouselItem = image.closest('.carousel-item');
      const width =
        bounds.width || (hiddenCarouselItem ? image.naturalWidth : 0);
      const height =
        bounds.height || (hiddenCarouselItem ? image.naturalHeight : 0);
      if (width < minimumWidth || height < minimumHeight) {
        return;
      }

      const caption = document.createElement('small');
      caption.className = 'image-source-caption';
      caption.textContent =
        image.dataset.imageSourceName || defaultSourceName;
      caption.style.display = 'block';
      caption.style.width = '100%';
      caption.style.marginTop = '0.25rem';
      caption.style.textAlign = 'center';
      caption.style.fontSize = '0.75rem';
      caption.style.lineHeight = '1.3';
      caption.style.opacity = '0.75';

      const imageContainer = image.parentElement;
      if (!imageContainer) {
        return;
      }

      const placementContainer =
        imageContainer.classList.contains('ratio') ||
        imageContainer.classList.contains('overflow-hidden') ||
        imageContainer.classList.contains('d-flex')
          ? imageContainer
          : image;
      placementContainer.insertAdjacentElement('afterend', caption);
      image.dataset.sourceCaption = 'added';
    };

    if (image.complete) {
      addCaption();
    } else {
      image.addEventListener('load', addCaption, { once: true });
    }
  }

  function scanImages(root) {
    if (root instanceof HTMLImageElement) {
      addImageCaption(root);
      return;
    }
    if (root.querySelectorAll) {
      root.querySelectorAll('img').forEach(addImageCaption);
    }
  }

  document.addEventListener('DOMContentLoaded', function () {
    scanImages(document);

    const carousel = document.getElementById('carouselBarber');
    const carouselCaption = document.getElementById(
      'carouselBarberSourceCaption'
    );
    if (carousel && carouselCaption) {
      const updateCarouselCaption = function () {
        const activeImage = carousel.querySelector(
          '.carousel-item.active img'
        );
        const sourceName =
          activeImage?.dataset.imageSourceName || defaultSourceName;
        carouselCaption.textContent = `Fuente: ${sourceName}`;
      };

      updateCarouselCaption();
      carousel.addEventListener('slid.bs.carousel', updateCarouselCaption);
    }

    const observer = new MutationObserver(function (mutations) {
      mutations.forEach(function (mutation) {
        mutation.addedNodes.forEach(scanImages);
      });
    });
    observer.observe(document.body, { childList: true, subtree: true });
  });
})();
