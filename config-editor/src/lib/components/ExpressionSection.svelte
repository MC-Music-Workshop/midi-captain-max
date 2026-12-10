<script lang="ts">
  import Accordion from './Accordion.svelte';
  import ExpressionPedal from './ExpressionPedal.svelte';
  import { config, currentPage, updateExpressionField, DEFAULT_EXPRESSION, DEVICE_HAS_EXPRESSION } from '$lib/formStore';

  let deviceType = $derived($config.device);
  let expression = $derived($currentPage.expression ?? DEFAULT_EXPRESSION);
  let isDisabled = $derived(!DEVICE_HAS_EXPRESSION[deviceType ?? 'std10']);
  let message = $derived(isDisabled ? `Not available on ${(deviceType ?? '').toUpperCase()}` : undefined);

</script>

<Accordion title="Expression Pedals" defaultOpen={!isDisabled} disabled={isDisabled} {message}>
  <div class="pedals-list">
    <ExpressionPedal 
      pedal={expression.exp1}
      name="Expression 1"
      onUpdate={(field, value) => updateExpressionField('exp1', field, value)}
    />
    <ExpressionPedal 
      pedal={expression.exp2}
      name="Expression 2"
      onUpdate={(field, value) => updateExpressionField('exp2', field, value)}
    />
  </div>
</Accordion>

<style>
  .pedals-list {
    display: flex;
    flex-direction: column;
    gap: 1.5rem;
  }
</style>
