$(document).ready(function () {
  var getReportsURLs = function () {
    var urls = {};
    $('#report_select option').each(function (i, elem) {
      urls[elem.value] = {
        product: elem.dataset.urlProduct,
        version: elem.dataset.urlVersion,
      };
    });

    return urls;
  };

  var getURL = function () {
    var report = $('#report_select').val();
    var product = $('#products_select').val();
    var version = $('#product_version_select').val();

    var url;
    var reportsURLs = getReportsURLs();

    if (version === 'Current Versions') {
      // That means there is no version set, so we only set the product.
      url = reportsURLs[report].product.replace('__PRODUCT__', product);
    } else {
      // There is both a product and a version.
      url = reportsURLs[report].version.replace('__PRODUCT__', product).replace('__VERSION__', version);
    }

    return url;
  };

  $('.version-nav').on('change', 'select:not(#dataset_select)', function () {
    window.location = getURL();
  });

  $('#dataset_select').on('change', async function () {
    const select = this;
    const form = select.form;
    const data = new FormData(form);
    // Prevent dataset changes until the new selection is saved. This needs to happen
    // after extracting the form data, since disabled elements are excluded from `FormData`.
    select.disabled = true;

    try {
      const response = await fetch(form.action, { method: 'POST', body: data });
      if (response.status !== 204) {
        throw new Error('Dataset preference was not saved');
      }
      const url = new URL(window.location.href);
      if (form.hasAttribute('data-apply-to-url') || url.searchParams.has('submission_type')) {
        // For topcrashers, we add submission_type to the URL, so we need to reload the page if
        // the dataset is changed. Reloading also makes sense whenever the submission_type
        // parameter is already present.
        url.searchParams.set('submission_type', select.selectedOptions[0].dataset.submissionType);
        window.location.assign(url.href);
      } else {
        window.location.reload();
      }
    } catch {
      form.reset();
      select.disabled = false;
      window.alert('Could not save the dataset selection. Please try again.');
    }
  });

  $('.user-info-button').on('click', function () {
    $(this).siblings('.user-info-menu').toggle();
  });

  $(document).on('click', function (event) {
    var userInfo = $('.user-info');
    if (!userInfo.is(event.target) && !userInfo.has(event.target).length) {
      $('.user-info-menu').hide();
    }
  });
});
