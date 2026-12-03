import { Component, Input, ChangeDetectionStrategy } from '@angular/core';

@Component({
  selector: 'gpf-enrichment-models-block',
  templateUrl: './enrichment-models-block.component.html',
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class EnrichmentModelsBlockComponent {
  @Input() public selectedDatasetId: string;
}
