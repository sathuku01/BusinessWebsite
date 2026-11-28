# TODO

- [x] Inspect and update payment form view rendering logic
  - [x] Replace `add_payment` in `ecommerce/views.py` to only supply orders with outstanding balance > 0
  - [x] Replace `update_payment` in `ecommerce/views.py` similarly
  - [x] Ensure required imports (`timezone`, `get_object_or_404`) exist
- [x] Update `ecommerce/templates/ecommerce/payment_form.html`
  - [x] Replace order dropdown HTML to show only unpaid orders (using `orders` passed from views)
  - [x] Replace balance box HTML (`#balanceBox`)
  - [x] Replace bottom `<script>` with new logic that pre-fills amount and updates balance box immediately
- [x] Validate
  - [x] Run `python manage.py check`
  - [x] Open payment form URL and verify dropdown + balance box behavior

